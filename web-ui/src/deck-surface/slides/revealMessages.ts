// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * Messages between the deck surface (and the Web UI's speaker view) and a sandboxed HTML deck
 * (reveal.js's postMessage API).
 *
 * The deck runs author scripts in an opaque-origin frame, so anything it posts is untrusted:
 * a message is taken only from the one frame it is expected from (`event.source`; the
 * surface's ui/SandboxFrame.tsx checks it before `parseRevealData`), only as a JSON string,
 * and only the fields read here are kept. Speaker notes are author HTML and are shown as text
 * (`notesText`), never put into the page as HTML.
 */

import type { RevealState } from "@/deck-surface/ports"

export type { RevealState }

export interface RevealMessage {
  /** reveal.js's event name ("ready", "slidechanged", "fragmentshown", …, or "callback"). */
  eventName: string
  state?: RevealState
  /** For a "callback": the API method that was called, and its result. */
  method?: string
  result?: unknown
}

function index(value: unknown): number | undefined {
  return typeof value === "number" && Number.isInteger(value) && value >= 0 && value < 10_000 ? value : undefined
}

function parseState(value: unknown): RevealState | undefined {
  if (!value || typeof value !== "object") return undefined
  const raw = value as Record<string, unknown>
  const indexh = index(raw.indexh)
  if (indexh === undefined) return undefined
  const state: RevealState = { indexh, indexv: index(raw.indexv) ?? 0 }
  const indexf = index(raw.indexf)
  if (indexf !== undefined) state.indexf = indexf
  return state
}

/**
 * The reveal.js message in what a deck frame posted, or null when it is not one: a JSON
 * string of at most 100,000 characters in reveal.js's form. Who sent it is not checked here.
 *
 * @param data - A `message` event's `data`
 */
export function parseRevealData(data: unknown): RevealMessage | null {
  if (typeof data !== "string" || data.length > 100_000) return null
  let parsed: unknown
  try {
    parsed = JSON.parse(data)
  } catch {
    return null
  }
  if (!parsed || typeof parsed !== "object") return null
  const raw = parsed as Record<string, unknown>
  if (raw.namespace !== "reveal" || typeof raw.eventName !== "string") return null
  const message: RevealMessage = { eventName: raw.eventName }
  const state = parseState(raw.state)
  if (state) message.state = state
  if (typeof raw.method === "string") message.method = raw.method
  if ("result" in raw) message.result = raw.result
  return message
}

/**
 * The reveal.js message in `event`, or null when it is not one from `source`.
 *
 * @param event - A `message` event
 * @param source - The deck frame's window; a message from any other window is ignored
 */
export function parseRevealMessage(event: MessageEvent, source: Window | null | undefined): RevealMessage | null {
  if (!source || event.source !== source) return null
  return parseRevealData(event.data)
}

/**
 * A request from a narrated deck's player (sdpm.engine.html.narration) in what a deck frame
 * posted, or null: `"speaker-view"` when `S` was pressed in the deck after the player heard
 * `hostHello`. The deck's own `S` is off in the player, and once the reader has clicked the
 * deck the key goes to the frame, not to the page. Only a short JSON string in that form is
 * taken; who sent it is not checked here.
 *
 * @param data - A `message` event's `data`
 */
export function parseDeckRequest(data: unknown): "speaker-view" | null {
  if (typeof data !== "string" || data.length > 200) return null
  try {
    const raw = JSON.parse(data) as Record<string, unknown> | null
    return raw && typeof raw === "object" && raw.namespace === "sdpm" && raw.event === "speaker-view" ? "speaker-view" : null
  } catch {
    return null
  }
}

/**
 * What the player tells a narrated deck about itself: it opens the speaker view on `S`, and with
 * `fullscreen` (the Present page) it has its own full screen button, so the bar hides its own.
 * A deck without narration ignores it (reveal.js takes only messages with a `method`).
 */
export function hostHello(fullscreen: boolean): string {
  return JSON.stringify({ namespace: "sdpm-host", host: "web-ui", fullscreen })
}

/** A call into the deck through reveal.js's postMessage API. */
export function revealCall(method: string, ...args: unknown[]): string {
  return JSON.stringify({ method, args })
}

const BLOCKS = new Set(["p", "div", "li", "ul", "ol", "h1", "h2", "h3", "h4", "h5", "h6", "blockquote", "pre", "tr", "section"])
/** Elements whose content is not text a reader sees. */
const SKIPPED = new Set(["script", "style", "template", "textarea", "title"])
const NAMED: Record<string, string> = { amp: "&", lt: "<", gt: ">", quot: "\"", apos: "'", nbsp: "\u00a0" }

function decodeEntities(text: string): string {
  return text.replace(/&(#x[0-9a-f]{1,6}|#[0-9]{1,7}|[a-z]{2,6});/gi, (whole, code: string) => {
    if (code[0] !== "#") return NAMED[code.toLowerCase()] ?? whole
    const n = code[1] === "x" || code[1] === "X" ? parseInt(code.slice(2), 16) : parseInt(code.slice(1), 10)
    return n > 0 && n <= 0x10ffff && !(n >= 0xd800 && n <= 0xdfff) ? String.fromCodePoint(n) : whole
  })
}

/**
 * The text of a slide's notes (reveal.js `getSlideNotes`, author HTML), with a line break
 * after each block and `<br>`. Tags are read past, never built: the result is only text, and
 * is shown as text. The content of `<script>`, `<style>` and the like is dropped.
 */
export function notesText(html: unknown): string {
  if (typeof html !== "string" || !html) return ""
  const lower = html.toLowerCase()
  let out = ""
  let text = ""
  const flush = () => { out += decodeEntities(text); text = "" }
  const breakLine = () => { flush(); if (out && !out.endsWith("\n")) out += "\n" }
  let i = 0
  while (i < html.length) {
    const lt = html.indexOf("<", i)
    if (lt < 0) { text += html.slice(i); break }
    text += html.slice(i, lt)
    if (lower.startsWith("<!--", lt)) {
      const end = html.indexOf("-->", lt + 4)
      i = end < 0 ? html.length : end + 3
      continue
    }
    const tag = /^<(\/?)([a-z][a-z0-9-]*)/.exec(lower.slice(lt, lt + 40))
    if (!tag) {
      if (lower[lt + 1] === "!" || lower[lt + 1] === "?") { // a doctype or processing instruction
        const end = html.indexOf(">", lt)
        i = end < 0 ? html.length : end + 1
      } else {
        text += "<"
        i = lt + 1
      }
      continue
    }
    // The end of the tag: the first ">" outside a quoted attribute value.
    let j = lt + tag[0].length
    let quote = ""
    for (; j < html.length; j++) {
      const c = html[j]
      if (quote) { if (c === quote) quote = "" }
      else if (c === "\"" || c === "'") quote = c
      else if (c === ">") break
    }
    i = j + 1
    const [, closing, name] = tag
    if (!closing && SKIPPED.has(name)) {
      const end = lower.indexOf(`</${name}`, i)
      i = end < 0 ? html.length : end
      continue
    }
    if (name === "br" || BLOCKS.has(name)) breakLine()
  }
  flush()
  return out.replace(/[ \t]+\n/g, "\n").replace(/\n{3,}/g, "\n\n").trim()
}
