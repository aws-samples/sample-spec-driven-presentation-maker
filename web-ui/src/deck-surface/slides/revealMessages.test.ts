// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0

import { describe, expect, it } from "vitest"
import { hostHello, notesText, parseDeckRequest, parseRevealData, parseRevealMessage, revealCall } from "./revealMessages"

const deck = {} as Window
const other = {} as Window

function event(data: unknown, source: Window | null = deck): MessageEvent {
  return { data, source } as unknown as MessageEvent
}

const SLIDE_CHANGED = JSON.stringify({ namespace: "reveal", eventName: "slidechanged", state: { indexh: 2, indexv: 0, indexf: 1, paused: false } })

describe("parseRevealMessage", () => {
  it("reads a reveal.js event from the deck frame, keeping only the slide position", () => {
    expect(parseRevealMessage(event(SLIDE_CHANGED), deck)).toEqual({ eventName: "slidechanged", state: { indexh: 2, indexv: 0, indexf: 1 } })
  })

  it("reads a callback's method and result", () => {
    const data = JSON.stringify({ namespace: "reveal", eventName: "callback", method: "getSlideNotes", result: "<p>Hi</p>", state: { indexh: 0 } })
    expect(parseRevealMessage(event(data), deck)).toEqual({ eventName: "callback", method: "getSlideNotes", result: "<p>Hi</p>", state: { indexh: 0, indexv: 0 } })
  })

  it("ignores a message from any other window, or with no source", () => {
    expect(parseRevealMessage(event(SLIDE_CHANGED, other), deck)).toBeNull()
    expect(parseRevealMessage(event(SLIDE_CHANGED, null), deck)).toBeNull()
    expect(parseRevealMessage(event(SLIDE_CHANGED), null)).toBeNull()
  })

  it("ignores what is not a JSON string of a reveal.js message", () => {
    for (const data of ["not json", "{", "null", "42", "[]", JSON.stringify({ eventName: "slidechanged" }),
      JSON.stringify({ namespace: "other", eventName: "x" }), JSON.stringify({ namespace: "reveal", eventName: 3 }),
      { namespace: "reveal", eventName: "slidechanged" }, "x".repeat(100_001)]) {
      expect(parseRevealMessage(event(data), deck), String(data).slice(0, 40)).toBeNull()
    }
  })

  it("drops a position that is not a small whole number", () => {
    for (const indexh of [-1, 1.5, "2", 1e9, null]) {
      const data = JSON.stringify({ namespace: "reveal", eventName: "ready", state: { indexh } })
      expect(parseRevealMessage(event(data), deck)).toEqual({ eventName: "ready" })
    }
  })
})

describe("parseRevealData", () => {
  it("reads a reveal.js message from what a frame posted, without asking who sent it", () => {
    expect(parseRevealData(SLIDE_CHANGED)).toEqual({ eventName: "slidechanged", state: { indexh: 2, indexv: 0, indexf: 1 } })
    const data = JSON.stringify({ namespace: "reveal", eventName: "callback", method: "getSlideNotes", result: null })
    expect(parseRevealData(data)).toEqual({ eventName: "callback", method: "getSlideNotes", result: null })
  })

  it("is null for what is not a JSON string of a reveal.js message", () => {
    for (const data of [undefined, null, 42, { namespace: "reveal", eventName: "ready" }, "not json", "[]",
      JSON.stringify({ namespace: "other", eventName: "x" }), "x".repeat(100_001)]) {
      expect(parseRevealData(data), String(data).slice(0, 40)).toBeNull()
    }
  })

  it("takes a message of 100,000 characters, not one more", () => {
    const base = JSON.stringify({ namespace: "reveal", eventName: "ready", pad: "" }).length
    const at = (length: number) => JSON.stringify({ namespace: "reveal", eventName: "ready", pad: "x".repeat(length - base) })
    expect(at(100_000)).toHaveLength(100_000)
    expect(parseRevealData(at(100_000))).toEqual({ eventName: "ready" })
    expect(parseRevealData(at(100_001))).toBeNull()
  })
})

describe("notesText", () => {
  it("is the notes' text, with a line per block and <br>", () => {
    expect(notesText("<p>First <b>point</b></p><ul><li>a</li><li>b</li></ul>one<br>two")).toBe("First point\na\nb\none\ntwo")
  })

  it("never keeps markup: scripts, handlers and images are text or dropped", () => {
    const text = notesText('<img src="x" onerror="window.hacked=1">Hi<script>window.hacked=2</script><style>p{}</style>')
    expect(text).toBe("Hi")
    expect((window as unknown as { hacked?: number }).hacked).toBeUndefined()
    expect(notesText("&lt;b&gt;literal&lt;/b&gt;")).toBe("<b>literal</b>")
  })

  it("reads past comments, quoted '>' in attributes and stray '<', and decodes entities", () => {
    expect(notesText('<!-- hidden <b>x</b> --><a title="a > b" href=\'c>d\'>link</a> and 1 < 2')).toBe("link and 1 < 2")
    expect(notesText("caf&eacute; &#233; &#x1F600; &bogus; &amp;lt;")).toBe("caf&eacute; é 😀 &bogus; &lt;")
    expect(notesText("<SCRIPT>alert(1)</SCRIPT>ok<textarea><b>no</b></textarea>")).toBe("ok")
    expect(notesText("unclosed <script>alert(1)")).toBe("unclosed")
  })

  it("is empty for no notes", () => {
    for (const value of [undefined, null, "", 3, {}]) expect(notesText(value)).toBe("")
  })
})

describe("revealCall", () => {
  it("is reveal.js's postMessage call", () => {
    expect(revealCall("setState", { indexh: 1 })).toBe('{"method":"setState","args":[{"indexh":1}]}')
    expect(revealCall("next")).toBe('{"method":"next","args":[]}')
  })
})

describe("parseDeckRequest", () => {
  const SPEAKER = JSON.stringify({ namespace: "sdpm", event: "speaker-view" })

  it("reads a narrated deck's speaker-view request", () => {
    expect(parseDeckRequest(SPEAKER)).toBe("speaker-view")
  })

  it("ignores anything else", () => {
    for (const data of ["not json", "null", "42", JSON.stringify({ namespace: "sdpm", event: "other" }),
      JSON.stringify({ namespace: "reveal", event: "speaker-view" }), SLIDE_CHANGED,
      { namespace: "sdpm", event: "speaker-view" }, SPEAKER + " ".repeat(200)]) {
      expect(parseDeckRequest(data), String(data).slice(0, 40)).toBeNull()
    }
  })
})

describe("hostHello", () => {
  it("is a short JSON string with the page's own full screen flag", () => {
    expect(JSON.parse(hostHello(true))).toEqual({ namespace: "sdpm-host", host: "web-ui", fullscreen: true })
    expect(JSON.parse(hostHello(false)).fullscreen).toBe(false)
  })
})
