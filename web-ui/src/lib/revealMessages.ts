// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * Messages between the Web UI and a sandboxed HTML deck (reveal.js's postMessage API).
 *
 * The deck runs author scripts in an opaque-origin frame, so anything it posts is untrusted:
 * a message is taken only from the one frame it is expected from (`event.source`), only as a
 * JSON string, and only the fields read here are kept. Speaker notes are author HTML and are
 * shown as text (`notesText`), never put into the page as HTML.
 */

/** reveal.js's slide position (`Reveal.getState()`); only these fields are kept. */
export interface RevealState {
  indexh: number
  indexv: number
  indexf?: number
}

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
 * The reveal.js message in `event`, or null when it is not one from `source`.
 *
 * @param event - A `message` event
 * @param source - The deck frame's window; a message from any other window is ignored
 */
export function parseRevealMessage(event: MessageEvent, source: Window | null | undefined): RevealMessage | null {
  if (!source || event.source !== source || typeof event.data !== "string" || event.data.length > 100_000) return null
  let data: unknown
  try {
    data = JSON.parse(event.data)
  } catch {
    return null
  }
  if (!data || typeof data !== "object") return null
  const raw = data as Record<string, unknown>
  if (raw.namespace !== "reveal" || typeof raw.eventName !== "string") return null
  const message: RevealMessage = { eventName: raw.eventName }
  const state = parseState(raw.state)
  if (state) message.state = state
  if (typeof raw.method === "string") message.method = raw.method
  if ("result" in raw) message.result = raw.result
  return message
}

/** A call into the deck through reveal.js's postMessage API. */
export function revealCall(method: string, ...args: unknown[]): string {
  return JSON.stringify({ method, args })
}

const BLOCKS = new Set(["P", "DIV", "LI", "UL", "OL", "H1", "H2", "H3", "H4", "H5", "H6", "BLOCKQUOTE", "PRE", "TR", "SECTION"])

/**
 * The text of a slide's notes (reveal.js `getSlideNotes`, author HTML), with a line break
 * after each block and `<br>`. The HTML is parsed into an inert document (no scripts run, no
 * images load) and only its text is read.
 */
export function notesText(html: unknown): string {
  if (typeof html !== "string" || !html) return ""
  const doc = new DOMParser().parseFromString(html, "text/html")
  let out = ""
  const walk = (node: Node) => {
    if (node.nodeType === Node.TEXT_NODE) {
      out += node.textContent ?? ""
      return
    }
    if (node.nodeType !== Node.ELEMENT_NODE) return
    const name = (node as Element).tagName
    if (name === "SCRIPT" || name === "STYLE" || name === "TEMPLATE") return
    if (name === "BR") {
      out += "\n"
      return
    }
    node.childNodes.forEach(walk)
    if (BLOCKS.has(name) && !out.endsWith("\n")) out += "\n"
  }
  doc.body.childNodes.forEach(walk)
  return out.replace(/[ \t]+\n/g, "\n").replace(/\n{3,}/g, "\n\n").trim()
}
