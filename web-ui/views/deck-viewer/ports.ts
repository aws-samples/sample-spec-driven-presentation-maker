// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * What the deck viewer hands the deck surface: the snapshot of a `deck` answer, and the ports,
 * each one `app_action` call or one message through the host (design §2.6). The calls come in
 * as parameters (`call`, `sendMessage`), so this file never touches the bridge; host.ts makes
 * them. The words a port rejects with come in too (`words`), read when the port fails, so a
 * reader who changed the language reads them in the new one.
 */

import { deckChanged } from "@/deck-surface"
import type {
  ArtDirection, BlocksChanged, ChatMessage, DeckOperations, DeckPorts, DeckSnapshot, Delivery, Operation, SlideBlock, SlideContent,
  StyleParts, StyleSummary, TemplateSummary,
} from "@/deck-surface"
import {
  isArtDirection, isBlocks, isOutlineSaved, isReview, isSlidePreview, isStylePreviews, isStyles, isTemplates,
  type DeckPayload, type StylePartsPayload,
} from "./shapes"

/** One `app_action` call: resolves with the answer's JSON, rejects with the server's words or a `HostRefused`. */
export type Call = (action: string, args: Record<string, unknown>) => Promise<unknown>
/** One message into the host's chat (`ui/message`): resolves with the host's result. */
export type SendMessage = (text: string) => Promise<{ isError?: boolean } | null | undefined>
export type WordKey = "badAnswer" | "hostRefusedCall" | "hostRefusedMessage" | "styleMissing" | "artDirectionUnreadable"
/** The view's words (`mcpViews.deckViewer.<key>`) in the language now in force. */
export type Words = (key: WordKey, values?: Record<string, string>) => string

/** The host refused the request itself (a JSON-RPC error): no server answered it. */
export class HostRefused extends Error {}
/** The server answered in a shape this view does not read (design §8). */
export class BadAnswer extends Error {
  constructor() { super("the answer is not in the shape this view reads") }
}

/** The words for why a call failed: the server's own, or the view's for the two failures above. */
export function reasonOf(error: unknown, words: Words): string {
  if (error instanceof BadAnswer) return words("badAnswer")
  if (error instanceof HostRefused) return words("hostRefusedCall", { reason: error.message })
  return error instanceof Error ? error.message : String(error)
}

export type OpenFlags = { file: boolean; folder: boolean } | null

/** One reading of the deck as the view keeps it: the surface's snapshot and what decides the ports. */
export interface ViewDeck { snapshot: DeckSnapshot; writable: boolean; open: OpenFlags }

export function toSnapshot(p: DeckPayload): DeckSnapshot {
  return {
    deckId: p.deck_id,
    title: p.name ?? null,
    location: p.open ? p.deck_id : null,
    owner: null,
    format: p.format,
    slideSize: { width: p.slide_size[0], height: p.slide_size[1] },
    slideShape: p.slide_shape ? { width: p.slide_shape[0], height: p.slide_shape[1] } : null,
    brief: p.brief,
    outline: p.outline_text,
    artDirection: p.art_direction,
    template: p.template,
    slides: p.slides.map((s) => ({ slug: s.slug, built: s.built, stamp: s.preview })),
    check: p.check,
    previewEnvironment: p.preview_environment,
    scriptWarnings: [],
    htmlDeck: null,
  }
}

export function toViewDeck(p: DeckPayload): ViewDeck {
  return { snapshot: toSnapshot(p), writable: p.writable, open: p.open }
}

/** Whether what the view itself reads of the deck (not the snapshot) differs: `writable` and `open`. */
export function outerChanged(a: ViewDeck, b: ViewDeck): boolean {
  return a.writable !== b.writable || a.open?.file !== b.open?.file || a.open?.folder !== b.open?.folder
}

/** The following's rule for a change: the surface's `deckChanged`, and the view's own fields. */
export function viewChanged(a: ViewDeck, b: ViewDeck): boolean {
  return deckChanged(a.snapshot, b.snapshot) || outerChanged(a, b)
}

/** At most this many names in one `style_previews` call (gallery.MAX_NAMES). */
export const STYLE_BATCH = 6

const CRC_TABLE = (() => {
  const table: number[] = []
  for (let n = 0; n < 256; n++) {
    let c = n
    for (let k = 0; k < 8; k++) c = c & 1 ? 0xEDB88320 ^ (c >>> 1) : c >>> 1
    table.push(c >>> 0)
  }
  return table
})()

/** CRC-32 of the text as UTF-8, what the server takes of each block (zlib.crc32). */
export function crc32(text: string): number {
  let c = 0xFFFFFFFF
  for (const byte of new TextEncoder().encode(text)) c = CRC_TABLE[(c ^ byte) & 0xFF] ^ (c >>> 8)
  return (c ^ 0xFFFFFFFF) >>> 0
}

const parts = (p: StylePartsPayload): StyleParts =>
  p.whole ? { head: "", prelude: "", slides: [p.slides[0]] } : { head: p.head, prelude: p.prelude, slides: p.slides }

/** Any answer: `open` says only what it opened, which the view does not show. */
const anything = (v: unknown): v is unknown => v !== undefined

export interface PortsDeck {
  deckId: string
  writable: boolean
  open: OpenFlags
  /** Whether the slide's file exists, in the latest reading (null: not in it). */
  built(slug: string): boolean | null
  /** Whether the latest reading lists an art direction. */
  artListed(): boolean
}

export interface PortsHost {
  sendMessage: SendMessage
  words: Words
  /**
   * How many blocks each slide's picture has, by slug and stamp: documents of another count
   * are not its. Held by the caller per deck, so the ports made again when `writable` or `open`
   * change still know what the slides they read had.
   */
  boxes?: Map<string, number>
}

/** The ports of design §2.6's table. No `openLink`, `storage` or `speaker`: a view frame has none of them. */
export function viewPorts(call: Call, deck: PortsDeck, { sendMessage, words, boxes = new Map() }: PortsHost): DeckPorts {
  const deck_id = deck.deckId

  async function ask<T>(action: string, args: Record<string, unknown>, shaped: (v: unknown) => v is T): Promise<T> {
    let answer: unknown
    try {
      answer = await call(action, { deck_id, ...args })
    } catch (e) {
      throw e instanceof HostRefused ? new Error(words("hostRefusedCall", { reason: e.message })) : e
    }
    if (!shaped(answer)) throw new Error(words("badAnswer"))
    return answer
  }

  async function loadSlide(slug: string): Promise<SlideContent> {
    const p = await ask("slide_preview", { slug }, isSlidePreview)
    if (!p.available) return { kind: "none", reason: deck.built(slug) === false ? "not-built" : "no-preview" }
    if (p.kind === "image") return { kind: "image", stamp: p.stamp, src: `data:${p.mimeType};base64,${p.data}` }
    const blocks = p.blocks ?? []
    boxes.set(`${slug}\n${p.stamp}`, blocks.length)
    return {
      kind: "svg", stamp: p.stamp, viewBox: p.viewBox, bgFill: p.bgFill, bgSvg: p.bgSvg, defs: p.defs, blocks,
      parts: p.components.map((svg, i) => {
        const d = p.detail?.[i]
        return d ? { svg, cls: d.class, bbox: d.bbox, changed: d.changed, chars: d.chars } : { svg, cls: null, bbox: null, changed: false, chars: 0 }
      }),
    }
  }

  async function loadBlocks(slug: string, stamp: string): Promise<SlideBlock[] | BlocksChanged> {
    const p = await ask("slide_blocks", { slug }, isBlocks)
    if (p.stamp !== stamp) return []
    const count = boxes.get(`${slug}\n${stamp}`)
    if (count !== undefined && count !== p.blocks.length) return []
    // A host may change the strings of a call's answer on their way (Kiro Crew redacts what
    // looks like a credential): a slide whose documents did not arrive whole keeps its pictures,
    // and the surface says so.
    if (!p.blocks.every((b) => crc32(b.html) === b.check)) return { changed: true }
    return p.blocks.map(({ x, y, width, height, html }) => ({ x, y, width, height, srcDoc: html }))
  }

  async function loadArtDirection(): Promise<ArtDirection> {
    const p = await ask("art_direction", {}, isArtDirection)
    if (p.available) return { kind: "slides", stamp: p.stamp, parts: parts(p) }
    // The deck names one that could not be read: a fault with its reason, not "none".
    if (deck.artListed()) throw new Error(words("artDirectionUnreadable"))
    return { kind: "none" }
  }

  async function listStyles(): Promise<StyleSummary[]> {
    const p = await ask("styles", {}, isStyles)
    return p.styles.map(({ name, description, source }) => ({ name, description, source }))
  }

  async function listTemplates(): Promise<TemplateSummary[]> {
    const p = await ask("templates", {}, isTemplates)
    return p.templates.map(({ name, description, source }) => ({ name, description, source }))
  }

  // Names asked in the same microtask go out together, STYLE_BATCH to a call, as the gallery asks.
  type Waiter = { resolve(parts: StyleParts): void; reject(error: unknown): void }
  let waiting = new Map<string, Waiter[]>()
  function flushStyles() {
    const asked = waiting
    waiting = new Map()
    const names = [...asked.keys()]
    for (let i = 0; i < names.length; i += STYLE_BATCH) {
      const batch = names.slice(i, i + STYLE_BATCH)
      ask("style_previews", { names: batch }, isStylePreviews).then((p) => {
        for (const name of batch) {
          const found = Object.prototype.hasOwnProperty.call(p.previews, name) ? p.previews[name] : undefined
          for (const w of asked.get(name) ?? []) {
            if (found && !p.missing.includes(name)) w.resolve(parts(found))
            else w.reject(new Error(words("styleMissing", { name })))
          }
        }
      }, (error) => {
        for (const name of batch) for (const w of asked.get(name) ?? []) w.reject(error)
      })
    }
  }
  function loadStyle(name: string): Promise<StyleParts> {
    return new Promise((resolve, reject) => {
      if (waiting.size === 0) queueMicrotask(flushStyles)
      const list = waiting.get(name) ?? []
      list.push({ resolve, reject })
      waiting.set(name, list)
    })
  }

  async function tellChat(message: ChatMessage): Promise<Delivery> {
    const answer = await sendMessage(message.text)
    if (answer && answer.isError) throw new Error(words("hostRefusedMessage"))
    // When the host sends it is not the view's to know: it is in the host's hands.
    return "handed"
  }

  const operation = (target: "file" | "folder", enabled: boolean): Operation => ({
    enabled,
    run: async () => { await ask("open", { target }, anything) },
  })
  const operations: DeckOperations | undefined = deck.open
    ? { openFile: operation("file", deck.open.file), openFolder: operation("folder", deck.open.folder) }
    : undefined

  const ports: DeckPorts = {
    loadSlide, loadBlocks, loadArtDirection, listStyles, loadStyle, listTemplates,
    ...(operations ? { operations } : {}),
  }
  if (!deck.writable) return ports
  return {
    ...ports,
    submitComments: async (review) => {
      const p = await ask("submit_review", { review }, isReview)
      return { id: p.id, message: p.message }
    },
    saveOutline: async (text, base) => ({ replaced: (await ask("save_outline", { text, base }, isOutlineSaved)).replaced }),
    tellChat,
    chooseStyle: (name) => tellChat({ text: `Use the style "${name}" for this deck (apply_style).` }),
    chooseTemplate: (name) => tellChat({ text: `Use the template "${name}" for this deck.` }),
  }
}
