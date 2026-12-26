// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * useDeckSurfacePorts — the Web UI's side of the deck surface's ports (`@/deck-surface`).
 *
 * The surface shows a function only when its port is passed, so what the deck page can do
 * for this deck and this reader is decided here, once: a port is left out when it cannot be
 * served. This hook is where the page's services and the browser meet the surface; the
 * surface itself imports neither. It is the one place of the deck page that reads `IS_LOCAL`
 * for the surface.
 *
 * - `loadSlide`: a slide with a compose payload and the deck's defs is SVG (the defs are read
 *   once per URL); else its preview: a frame for an HTML deck's slide, an image otherwise; else
 *   no preview.
 * - `loadBlocks`: the documents of a slide's HTML blocks paired with the compose payload's boxes.
 * - `submitComments`: the API writes the review file and answers with the chat message.
 *   Left out when the reader cannot write to the deck's chat (a deck that is not theirs, a
 *   deck that is not open yet) and below the phone breakpoint, where comments are not drawn.
 * - `tellChat`: sends the message through the chat panel and resolves once it is in the chat
 *   (the agent's turn is not waited for); throws when the chat refused it. Left out when the
 *   reader cannot chat.
 * - `saveOutline`: writes `specs/outline.md` through the API (the server keeps no base to
 *   compare with, so it never reports `replaced`). Left out when the reader cannot chat with
 *   the open deck: the outline is then read-only.
 * - `storage`: localStorage, wrapped so it never throws.
 * - `openLink`: a link of the brief opens in a new tab that cannot reach this one.
 * - `loadArtDirection`: the art direction the page last read; HTML is the style's sample slides
 *   (`splitStyleSlides`; a document without slide marks is one slide), anything else the older
 *   Markdown form.
 * - `listStyles`, `loadStyle`, `listTemplates`: the reader's styles (with each cover, built from
 *   the list) and templates, the hidden built-ins left out (a hidden template that is the deck's
 *   own stays); a style's slides from its display HTML.
 * - `chooseStyle`, `chooseTemplate`: `@style:<name>` / `@template:<name>` put into the chat's
 *   input (`inserted`). Left out when the reader cannot chat.
 * - `operations`: open the folder and the file (Local); download, present and print to PDF
 *   (the AWS stack). An operation the deck cannot do is left out.
 * - `speaker`: the speaker view's window, for an HTML deck that is built; the page renders
 *   `speakerPortal`.
 *
 * `snapshotOf` turns the deck the page read into the surface's `DeckSnapshot`, `deckReadOf` says
 * where the reading is (`DeckRead`, design §2.5), and `agentOf` what the agent is doing.
 */

import { useLayoutEffect, useMemo, useRef, type ReactNode, type RefObject } from "react"
import { useTranslations } from "next-intl"
import type {
  AgentState, ArtDirection, BlockBox, DeckOperations, DeckPorts, DeckRead, DeckSnapshot, SlideContent, StyleParts, SurfaceTab, SvgPart,
} from "@/deck-surface"
import type { ChatPanelHandle } from "@/components/chat/ChatPanel"
import { buildCoverDoc, splitStyleSlides } from "@/components/StyleSlidePreview"
import { useSpeakerWindow } from "@/components/deck/useSpeakerWindow"
import { deckDisplay } from "@/lib/deckTitle"
import { visibleOnly } from "@/lib/hiddenBuiltins"
import { IS_LOCAL } from "@/lib/mode"
import { presentPath } from "@/lib/present"
import { isHtmlPreview, previewIdentity } from "@/lib/preview"
import { buildToken } from "@/lib/slashToken"
import { surfaceStorage } from "@/lib/surfaceStorage"
import {
  createReview, downloadDeckPptx, fetchHtmlUrl, fetchStyleDetail, fetchStyles, fetchTemplates, putOutline, type DeckDetail,
} from "@/services/deckService"
import { openInOs } from "@/services/localService"

export interface DeckSurfacePortsInput {
  /** The open deck; null while there is none to send to. */
  deckId: string | null
  /** Whether this reader may talk to the deck's agent (owner of an open deck). */
  canChat: boolean
  /** Phone width: the comment tool is not offered. */
  isMobile: boolean
  idToken: string
  /** The deck page's chat panel, which `tellChat` sends through. */
  chatRef: RefObject<ChatPanelHandle | null>
  /** The deck as the page last read it; null while there is none. */
  deck?: DeckDetail | null
}

export interface DeckSurfacePorts {
  ports: DeckPorts
  /** The speaker view's window, drawn by the page wherever it likes (a portal). */
  speakerPortal: ReactNode
}

const COMPOSE_VERSION = 1

interface ComposeComponent { class: string; bbox: SvgPart["bbox"]; text: string; svg: string; changed: boolean }
interface ComposeData { version: number; viewBox: string; bgFill: string; bgSvg: string | null; components: ComposeComponent[]; blocks?: unknown }

function isComposeData(value: unknown): value is ComposeData {
  if (!value || typeof value !== "object") return false
  const data = value as Partial<ComposeData>
  return data.version === COMPOSE_VERSION
    && typeof data.viewBox === "string"
    && typeof data.bgFill === "string"
    && (data.bgSvg === null || typeof data.bgSvg === "string")
    && Array.isArray(data.components)
    && data.components.every((c) => Boolean(c) && typeof c.class === "string" && typeof c.text === "string"
      && typeof c.svg === "string" && typeof c.changed === "boolean")
}

function isFraction(value: unknown): value is number {
  return typeof value === "number" && Number.isFinite(value) && value >= 0 && value <= 1
}

/** The `blocks` of a compose payload; an absent or malformed list is no blocks. */
export function parseBlockBoxes(value: unknown): BlockBox[] {
  if (!Array.isArray(value)) return []
  const boxes: BlockBox[] = []
  for (const item of value) {
    const box = item as Partial<BlockBox> | null
    if (!box || typeof box !== "object" || ![box.x, box.y, box.width, box.height].every(isFraction)) return []
    boxes.push({ x: box.x!, y: box.y!, width: box.width!, height: box.height! })
  }
  return boxes
}

function fnv1a(text: string): string {
  let hash = 0x811c9dc5
  for (let i = 0; i < text.length; i++) {
    hash ^= text.charCodeAt(i)
    hash = Math.imul(hash, 0x01000193)
  }
  return (hash >>> 0).toString(16)
}

/** The stamp of an art direction: its length and its FNV-1a hash, in hex. */
export const artStamp = (text: string) => `${text.length.toString(16)}-${fnv1a(text)}`

/** A style's HTML as its slides; a document without slide marks is one slide. */
const styleParts = (html: string): StyleParts => splitStyleSlides(html) ?? { head: "", prelude: "", slides: [html] }

/** A deck.json template value as its name: "templates/corporate.pptx" is "corporate". */
const templateName = (raw: string | null | undefined) => (raw ? raw.replace(/\.pptx$/, "").split("/").pop() || null : null)

/** The deck the page read, as the surface reads it (design §2.5). */
export function snapshotOf(deck: DeckDetail, owner: string | null): DeckSnapshot {
  const art = deck.specs?.artDirection ?? null
  return {
    deckId: deck.deckId,
    title: deckDisplay(deck.name).title,
    location: null,
    owner,
    format: deck.outputFormat ?? "pptx",
    slideSize: deck.slideSize ?? { width: 1920, height: 1080 },
    slideShape: null,
    brief: deck.specs?.brief ?? null,
    outline: deck.specs?.outline ?? null,
    artDirection: art === null ? null : artStamp(art),
    template: deck.template ?? null,
    slides: deck.slides.map((s) => {
      const url = s.composeUrl ?? s.previewUrl
      return { slug: s.slug, notes: s.notes ?? null, built: null, stamp: url ? previewIdentity(url) : null }
    }),
    check: null,
    previewEnvironment: null,
    scriptWarnings: deck.scriptWarnings ?? [],
    htmlDeck: deck.htmlUrl ? { playerSrc: deck.htmlUrl, build: previewIdentity(deck.htmlUrl.split("#")[0]) } : null,
  }
}

/** Readings that fail one after the other before the deck is said to be unreadable (about 13 s: now, then 1, 2, 4 and 6 s later). */
export const LOAD_FAILURES_SHOWN = 5

const EMPTY: DeckRead = { status: "empty" }
const LOADING: DeckRead = { status: "loading" }

export interface DeckReadInput {
  /** The deck as the surface reads it (`snapshotOf`, kept between renders); null before it is read. */
  snapshot: DeckSnapshot | null
  isNew: boolean
  createdDeckId: string | null
  activeDeckId: string | null
  loadFailures: number
  loadError: string
  reload(): void
}

/**
 * Where the page's reading of the deck is (design §2.5): `ready` once it is read; `empty` for a
 * new deck without an id, and for the deck made on this page while its first reading is awaited;
 * `loading` for a deck opened from the list or a link; `failed`, with the last reason and Reload,
 * after `LOAD_FAILURES_SHOWN` readings failed (the polling goes on and `ready` follows a reading
 * that works).
 */
export function deckReadOf({ snapshot, isNew, createdDeckId, activeDeckId, loadFailures, loadError, reload }: DeckReadInput): DeckRead {
  if (snapshot) return { status: "ready", deck: snapshot }
  if (isNew) return EMPTY
  if (loadFailures >= LOAD_FAILURES_SHOWN) return { status: "failed", message: loadError, retry: reload }
  if (createdDeckId !== null && createdDeckId === activeDeckId) return EMPTY
  return LOADING
}

const TABS: readonly string[] = ["brief", "artDirection", "outline", "slides"] satisfies SurfaceTab[]

/** What the agent is doing: the phase the chat saw, when it is one of the surface's tabs. */
export function agentOf(busy: boolean, phase: string | null): AgentState {
  return { busy, phase: phase !== null && TABS.includes(phase) ? (phase as SurfaceTab) : null }
}

export function useDeckSurfacePorts({ deckId, canChat, isMobile, idToken, chatRef, deck = null }: DeckSurfacePortsInput): DeckSurfacePorts {
  const t = useTranslations("decksPage")
  // The loaders read the deck as it is when they are called (a slide asked for may have a newer URL).
  const deckRef = useRef(deck)
  // A layout effect: the surface's first reads run in its (child) passive effects, which come
  // after every layout effect but before this hook's passive ones.
  useLayoutEffect(() => { deckRef.current = deck })
  const defs = useRef(new Map<string, Promise<string>>())
  const boxes = useRef(new Map<string, BlockBox[]>())

  const format = deck?.outputFormat ?? "pptx"
  const htmlUrl = format === "html" ? deck?.htmlUrl ?? null : null
  const pptxUrl = format === "pptx" ? deck?.pptxUrl ?? null : null
  const speakerNotes = deck?.speakerNotes
  const openDeckId = deck?.deckId ?? null
  const { port: speakerPort, portal: speakerPortal } = useSpeakerWindow({ htmlUrl: htmlUrl ?? "", deckName: deck?.name, slideSize: deck?.slideSize })

  const operations = useMemo<DeckOperations | undefined>(() => {
    if (!openDeckId) return undefined
    const id = openDeckId
    if (IS_LOCAL) {
      const file = htmlUrl ? "output.html" : pptxUrl ? "output.pptx" : null
      return {
        openFolder: { enabled: true, run: () => openInOs(id) },
        ...(file ? { openFile: { enabled: true, run: () => openInOs(id, file) } } : {}),
      }
    }
    if (pptxUrl) {
      return {
        downloads: [
          { id: "pptx", enabled: speakerNotes !== "markdown", run: () => downloadDeckPptx(id, idToken, { withNotes: true }) },
          { id: "pptx-without-notes", enabled: true, run: () => downloadDeckPptx(id, idToken, { withNotes: false }) },
        ],
      }
    }
    if (!htmlUrl) return undefined
    return {
      // The Present page is a Web UI page behind the same sign-in that fetches the deck's URL
      // itself: no link to the deck leaves the app.
      present: {
        enabled: true,
        run: async () => { window.open(presentPath(id), "_blank", "noopener") },
      },
      // The print view, to print to a PDF. The tab opens inside the click (pop-up blockers),
      // drops its opener, then goes to the 15-minute URL once it arrives.
      printPdf: {
        enabled: true,
        run: async () => {
          const tab = window.open("about:blank", "_blank")
          if (tab) tab.opener = null
          try {
            const { url } = await fetchHtmlUrl(id, "print", idToken)
            const target = `${url}#print-pdf`
            if (tab) tab.location.replace(target)
            else window.open(target, "_blank", "noopener,noreferrer")
          } catch (err) {
            tab?.close()
            throw err
          }
        },
      },
      // output.html as a file: the URL is an attachment.
      downloads: [{
        id: "html",
        enabled: true,
        run: async () => { window.location.assign((await fetchHtmlUrl(id, "download", idToken)).url) },
      }],
    }
  }, [openDeckId, htmlUrl, pptxUrl, speakerNotes, idToken])

  const ports = useMemo<DeckPorts>(() => {
    const readJson = async (url: string): Promise<unknown> => {
      const response = await fetch(url)
      if (!response.ok) throw new Error(t("previewUnreadable", { status: response.status }))
      try {
        return await response.json()
      } catch {
        throw new Error(t("previewMalformed"))
      }
    }
    const readDefs = (url: string): Promise<string> => {
      let read = defs.current.get(url)
      if (!read) {
        read = readJson(url).then((data) => {
          const value = data as { version?: unknown; defs?: unknown } | null
          if (!value || value.version !== COMPOSE_VERSION || typeof value.defs !== "string") throw new Error(t("previewMalformed"))
          return value.defs
        })
        read.catch(() => defs.current.delete(url))
        defs.current.set(url, read)
      }
      return read
    }

    const insert = (token: string) => {
      const chat = chatRef.current
      if (!chat) throw new Error(t("chatRefused"))
      chat.insertAtCursor(token)
      return "inserted" as const
    }

    return {
      async loadSlide(slug, stamp): Promise<SlideContent> {
        const current = deckRef.current
        const slide = current?.slides.find((s) => s.slug === slug)
        if (!current || !slide) return { kind: "none", reason: "no-preview" }
        if (slide.composeUrl && current.defsUrl) {
          const [deckDefs, data] = await Promise.all([readDefs(current.defsUrl), readJson(slide.composeUrl)])
          if (!isComposeData(data) || (!data.bgSvg && data.components.length === 0)) throw new Error(t("previewMalformed"))
          const blocks = parseBlockBoxes(data.blocks)
          boxes.current.set(`${slug}\n${stamp}`, blocks)
          return {
            kind: "svg",
            stamp,
            viewBox: data.viewBox,
            bgFill: data.bgFill || "#000",
            bgSvg: data.bgSvg,
            defs: deckDefs,
            parts: data.components.map((c) => ({ svg: c.svg, cls: c.class || null, bbox: c.bbox ?? null, changed: c.changed, chars: c.text.length })),
            blocks,
          }
        }
        if (slide.previewUrl) return { kind: isHtmlPreview(slide.previewUrl) ? "frame" : "image", stamp, src: slide.previewUrl }
        return { kind: "none", reason: "no-preview" }
      },
      async loadBlocks(slug, stamp) {
        const known = boxes.current.get(`${slug}\n${stamp}`) ?? []
        const urls = deckRef.current?.slides.find((s) => s.slug === slug)?.blockUrls ?? []
        // Box i and document i are one block only when both lists come from the same build.
        if (urls.length !== known.length) return []
        return known.flatMap((box, i) => {
          const src = urls[i]
          return src ? [{ ...box, src }] : []
        })
      },
      submitComments: deckId && canChat && !isMobile
        ? (submission) => createReview(deckId, submission, idToken)
        : undefined,
      tellChat: canChat
        ? async ({ text, display }, options) => {
          const chat = chatRef.current
          const ok = chat ? await chat.sendMessage(text, { displayContent: display, onTurnFailed: options?.onTurnFailed }) : false
          if (!ok) throw new Error(t("chatRefused"))
          return "sent"
        }
        : undefined,
      saveOutline: deckId && canChat
        ? (text) => putOutline(deckId, text, idToken).then(() => ({ replaced: false }))
        : undefined,
      storage: surfaceStorage,
      operations,
      openLink: (url) => { window.open(url, "_blank", "noopener,noreferrer") },
      async loadArtDirection(): Promise<ArtDirection> {
        const text = deckRef.current?.specs?.artDirection ?? null
        if (text === null) return { kind: "none" }
        const stamp = artStamp(text)
        return text.trim().startsWith("<") ? { kind: "slides", stamp, parts: styleParts(text) } : { kind: "markdown", stamp, text }
      },
      ...(idToken ? {
        listStyles: async () => visibleOnly(await fetchStyles(idToken)).map((style) => ({
          name: style.name,
          description: style.description ?? "",
          kind: style.kind,
          ...(style.html ? { cover: buildCoverDoc(style.html) } : {}),
        })),
        loadStyle: async (name: string) => {
          const detail = await fetchStyleDetail(name, idToken)
          const html = detail?.html || detail?.fullHtml || ""
          if (!html) throw new Error(t("styleUnreadable"))
          return styleParts(html)
        },
        listTemplates: async () => {
          const current = templateName(deckRef.current?.template)
          return (await fetchTemplates(idToken))
            .filter((template) => !template.hidden || template.name === current)
            .map(({ name, description, kind }) => ({ name, description: description ?? "", kind }))
        },
      } : {}),
      ...(canChat ? {
        chooseStyle: async (name: string) => insert(buildToken({ kind: "style", name })),
        chooseTemplate: async (name: string) => insert(buildToken({ kind: "template", name })),
      } : {}),
      speaker: htmlUrl ? speakerPort : undefined,
    }
  }, [deckId, canChat, isMobile, idToken, chatRef, t, operations, htmlUrl, speakerPort])

  return { ports, speakerPortal }
}
