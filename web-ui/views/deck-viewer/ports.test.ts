// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0

import { describe, expect, it, vi } from "vitest"
import {
  BadAnswer, HostRefused, STYLE_BATCH, crc32, outerChanged, reasonOf, toSnapshot, toViewDeck, viewChanged, viewPorts,
  type PortsDeck, type Words,
} from "./ports"
import { deckPayload, imagePreview, styleParts, svgPreview } from "./testing/fixtures"

const words: Words = (key, values) => (values ? `${key} ${JSON.stringify(values)}` : key)

type Answer = unknown | ((args: Record<string, unknown>) => unknown)

/** A `call` that answers each action from `answers` and records every call. */
function fakeCall(answers: Record<string, Answer>) {
  const calls: { action: string; args: Record<string, unknown> }[] = []
  const call = vi.fn(async (action: string, args: Record<string, unknown>) => {
    calls.push({ action, args })
    const answer = answers[action]
    if (answer instanceof Error) throw answer
    return typeof answer === "function" ? (answer as (a: Record<string, unknown>) => unknown)(args) : answer
  })
  return { call, calls }
}

function deckOf(change: Partial<PortsDeck> = {}): PortsDeck {
  return { deckId: "decks/q3", writable: true, open: { file: true, folder: false }, built: () => true, artListed: () => false, ...change }
}

function make(answers: Record<string, Answer>, deck: Partial<PortsDeck> = {}, sent: { isError?: boolean } | undefined = {}) {
  const { call, calls } = fakeCall(answers)
  const sendMessage = vi.fn(async () => sent)
  return { ports: viewPorts(call, deckOf(deck), { sendMessage, words }), calls, sendMessage }
}

describe("toSnapshot", () => {
  it("is the deck answer in the surface's words (design §2.6)", () => {
    expect(toSnapshot(deckPayload())).toEqual({
      deckId: "decks/q3",
      title: "Q3 review",
      location: "decks/q3",
      owner: null,
      format: "pptx",
      slideSize: { width: 1920, height: 1080 },
      slideShape: null,
      brief: "# Brief\n",
      outline: "# Q3\n- [title] Q3\n- [plan] The plan\n",
      artDirection: "4c2a",
      template: "sample",
      slides: [{ slug: "title", built: true, stamp: "a1" }, { slug: "plan", built: false, stamp: null }],
      check: { ok: true, errors: [], warnings: [], slugs: ["title", "plan"] },
      previewEnvironment: null,
      scriptWarnings: [],
      htmlDeck: null,
    })
  })

  it("has a location only where the server opens files, and a shape where one was measured", () => {
    const s = toSnapshot(deckPayload({ open: null, name: null, slide_shape: [1920, 1440] }))
    expect(s.location).toBeNull()
    expect(s.title).toBeNull()
    expect(s.slideShape).toEqual({ width: 1920, height: 1440 })
  })
})

describe("what counts as a change", () => {
  it("writable and open are the view's own; the rest is the surface's rule", () => {
    const a = toViewDeck(deckPayload())
    expect(outerChanged(a, toViewDeck(deckPayload()))).toBe(false)
    expect(outerChanged(a, toViewDeck(deckPayload({ writable: false })))).toBe(true)
    expect(outerChanged(a, toViewDeck(deckPayload({ open: null })))).toBe(true)
    expect(outerChanged(a, toViewDeck(deckPayload({ open: { file: false, folder: true } })))).toBe(true)
    expect(viewChanged(a, toViewDeck(deckPayload()))).toBe(false)
    expect(viewChanged(a, toViewDeck(deckPayload({ writable: false })))).toBe(true)
    expect(viewChanged(a, toViewDeck(deckPayload({ brief: "# Other\n" })))).toBe(true)
  })
})

describe("reasonOf", () => {
  it("says the server's words, or the view's for an answer of another shape and a refused call", () => {
    expect(reasonOf(new Error("no such deck"), words)).toBe("no such deck")
    expect(reasonOf(new BadAnswer(), words)).toBe("badAnswer")
    expect(reasonOf(new HostRefused("busy"), words)).toBe(`hostRefusedCall {"reason":"busy"}`)
  })
})

describe("loadSlide", () => {
  it("pairs the SVG components with their detail, and the blocks' boxes", async () => {
    const { ports, calls } = make({ slide_preview: svgPreview })
    expect(await ports.loadSlide("title", "a1")).toEqual({
      kind: "svg", stamp: "a1", viewBox: "0 0 1920 1080", bgFill: "#fff", bgSvg: null, defs: "",
      parts: [
        { svg: "<g id=\"t\"/>", cls: "content", bbox: { x: 0, y: 0, w: 10, h: 10 }, changed: true, chars: 4 },
        { svg: "<rect/>", cls: "layout", bbox: null, changed: false, chars: 0 },
      ],
      blocks: [{ x: 0.1, y: 0.1, width: 0.5, height: 0.5 }],
    })
    expect(calls).toEqual([{ action: "slide_preview", args: { deck_id: "decks/q3", slug: "title" } }])
  })

  it("draws the components whole without detail", async () => {
    const bare = Object.fromEntries(Object.entries(svgPreview).filter(([key]) => key !== "detail" && key !== "blocks"))
    const { ports } = make({ slide_preview: bare })
    const content = await ports.loadSlide("title", "a1")
    expect(content.kind === "svg" && content.parts).toEqual([
      { svg: "<g id=\"t\"/>", cls: null, bbox: null, changed: false, chars: 0 },
      { svg: "<rect/>", cls: null, bbox: null, changed: false, chars: 0 },
    ])
    expect(content.kind === "svg" && content.blocks).toEqual([])
  })

  it("makes a JPEG a data: URL", async () => {
    const { ports } = make({ slide_preview: imagePreview })
    expect(await ports.loadSlide("title", "j1")).toEqual({ kind: "image", stamp: "j1", src: "data:image/jpeg;base64,AAAA" })
  })

  it("says why there is nothing: the slide is not built, or it has no preview", async () => {
    const answers = { slide_preview: { slug: "plan", available: false } }
    expect(await make(answers, { built: () => false }).ports.loadSlide("plan", "")).toEqual({ kind: "none", reason: "not-built" })
    expect(await make(answers, { built: () => true }).ports.loadSlide("plan", "")).toEqual({ kind: "none", reason: "no-preview" })
    expect(await make(answers, { built: () => null }).ports.loadSlide("plan", "")).toEqual({ kind: "none", reason: "no-preview" })
  })

  it("rejects with the view's words for an answer of another shape, and for a call the host refused", async () => {
    await expect(make({ slide_preview: { slug: "title", available: true, kind: "svg" } }).ports.loadSlide("title", "a1"))
      .rejects.toThrow("badAnswer")
    await expect(make({ slide_preview: new HostRefused("not now") }).ports.loadSlide("title", "a1"))
      .rejects.toThrow(`hostRefusedCall {"reason":"not now"}`)
    await expect(make({ slide_preview: new Error("slug must be a slide slug") }).ports.loadSlide("x", "a1"))
      .rejects.toThrow("slug must be a slide slug")
  })
})

describe("loadBlocks", () => {
  const block = (html: string, check = crc32(html)) => ({ x: 0.1, y: 0.1, width: 0.5, height: 0.5, html, check })

  it("hands over the documents whose CRC-32 matches", async () => {
    const { ports, calls } = make({ slide_blocks: { slug: "title", stamp: "a1", blocks: [block("<p>日本語</p>")] } })
    expect(await ports.loadBlocks!("title", "a1")).toEqual([{ x: 0.1, y: 0.1, width: 0.5, height: 0.5, srcDoc: "<p>日本語</p>" }])
    expect(calls[0]).toEqual({ action: "slide_blocks", args: { deck_id: "decks/q3", slug: "title" } })
  })

  it("the CRC-32 is zlib's, of the text as UTF-8", () => {
    expect(crc32("")).toBe(0)
    expect(crc32("The quick brown fox jumps over the lazy dog")).toBe(0x414FA339)
    expect(crc32("日本語")).toBe(0xA80B52E5)
  })

  it("drops every block when one document arrived changed, and says they changed", async () => {
    const { ports } = make({ slide_blocks: { slug: "title", stamp: "a1", blocks: [block("<p>a</p>"), block("<p>[REDACTED]</p>", crc32("<p>key</p>"))] } })
    expect(await ports.loadBlocks!("title", "a1")).toEqual({ changed: true })
  })

  it("ports made again for the same deck keep the picture's count of boxes", async () => {
    const boxes = new Map<string, number>()
    const answers = { slide_preview: svgPreview, slide_blocks: { slug: "title", stamp: "a1", blocks: [block("<p>"), block("<i>")] } }
    const { call } = fakeCall(answers)
    const first = viewPorts(call, deckOf(), { sendMessage: vi.fn(), words, boxes })
    await first.loadSlide("title", "a1")
    const again = viewPorts(call, deckOf({ writable: false }), { sendMessage: vi.fn(), words, boxes })
    expect(await again.loadBlocks!("title", "a1")).toEqual([])
  })

  it("drops documents of another build, or of another count than the picture's boxes", async () => {
    expect(await make({ slide_blocks: { slug: "title", stamp: "b2", blocks: [block("<p>")] } }).ports.loadBlocks!("title", "a1")).toEqual([])
    const { ports } = make({ slide_preview: svgPreview, slide_blocks: { slug: "title", stamp: "a1", blocks: [block("<p>"), block("<i>")] } })
    await ports.loadSlide("title", "a1")
    expect(await ports.loadBlocks!("title", "a1")).toEqual([])
  })
})

describe("the art direction, the styles and the templates", () => {
  it("loadArtDirection: the sample slides, the whole document, or none", async () => {
    expect(await make({ art_direction: { available: true, stamp: "s1", ...styleParts } }).ports.loadArtDirection!("s1"))
      .toEqual({ kind: "slides", stamp: "s1", parts: styleParts })
    expect(await make({ art_direction: { available: true, stamp: "s1", head: "", prelude: "", slides: ["<html>"], whole: true } }).ports.loadArtDirection!("s1"))
      .toEqual({ kind: "slides", stamp: "s1", parts: { head: "", prelude: "", slides: ["<html>"] } })
    expect(await make({ art_direction: { available: false, stamp: null } }).ports.loadArtDirection!("s1")).toEqual({ kind: "none" })
  })

  it("loadArtDirection: one the deck lists and cannot be read is a fault with its reason", async () => {
    await expect(make({ art_direction: { available: false, stamp: null } }, { artListed: () => true }).ports.loadArtDirection!("s1"))
      .rejects.toThrow("artDirectionUnreadable")
    expect(await make({ art_direction: { available: false, stamp: null } }, { artListed: () => false }).ports.loadArtDirection!("s1"))
      .toEqual({ kind: "none" })
  })

  it("listStyles and listTemplates pass no cover", async () => {
    const choice = { name: "ink", description: "Dark", source: "builtin" }
    const { ports, calls } = make({ styles: { styles: [choice] }, templates: { templates: [{ ...choice, source: "user" }] } })
    expect(await ports.listStyles!()).toEqual([choice])
    expect(await ports.listTemplates!()).toEqual([{ ...choice, source: "user" }])
    expect(calls.map((c) => c.action)).toEqual(["styles", "templates"])
  })

  it("loadStyle asks the names of one moment together, at most six to a call", async () => {
    const names = ["a", "b", "c", "d", "e", "f", "g"]
    const { ports, calls } = make({
      style_previews: (args: Record<string, unknown>) => ({
        previews: Object.fromEntries((args.names as string[]).filter((n) => n !== "c").map((n) => [n, { ...styleParts, head: n }])),
        missing: (args.names as string[]).includes("c") ? ["c"] : [],
      }),
    })
    const results = await Promise.allSettled([...names, "a"].map((name) => ports.loadStyle!(name)))
    expect(STYLE_BATCH).toBe(6)
    expect(calls.map((c) => c.args.names)).toEqual([["a", "b", "c", "d", "e", "f"], ["g"]])
    expect(results.map((r) => (r.status === "fulfilled" ? r.value.head : (r.reason as Error).message)))
      .toEqual(["a", "b", `styleMissing {"name":"c"}`, "d", "e", "f", "g", "a"])
  })

  it("loadStyle rejects the whole batch when the call fails", async () => {
    const { ports } = make({ style_previews: new Error("names must be strings") })
    await expect(Promise.all([ports.loadStyle!("a"), ports.loadStyle!("b")])).rejects.toThrow("names must be strings")
  })
})

describe("what writes, and what opens", () => {
  it("a deck the caller may not write to has no port that writes or tells the chat", () => {
    const { ports } = make({}, { writable: false })
    expect(Object.keys(ports).sort()).toEqual(
      ["listStyles", "listTemplates", "loadArtDirection", "loadBlocks", "loadSlide", "loadStyle", "operations"],
    )
  })

  it("a writable deck has them, and no openLink, storage or speaker", () => {
    const { ports } = make({})
    expect(Object.keys(ports).sort()).toEqual([
      "chooseStyle", "chooseTemplate", "listStyles", "listTemplates", "loadArtDirection", "loadBlocks", "loadSlide", "loadStyle",
      "operations", "saveOutline", "submitComments", "tellChat",
    ])
  })

  it("submitComments saves the review; saveOutline the outline", async () => {
    const { ports, calls } = make({ submit_review: { id: "r1", message: "[review:r1]" }, save_outline: { bytes: 4, replaced: true } })
    const review = { note: null, comments: [] }
    expect(await ports.submitComments!(review)).toEqual({ id: "r1", message: "[review:r1]" })
    expect(await ports.saveOutline!("# New\n", "# Old\n")).toEqual({ replaced: true })
    expect(calls).toEqual([
      { action: "submit_review", args: { deck_id: "decks/q3", review } },
      { action: "save_outline", args: { deck_id: "decks/q3", text: "# New\n", base: "# Old\n" } },
    ])
  })

  it("tellChat hands the text to the host and says handed; a refusal is the view's words", async () => {
    const { ports, sendMessage } = make({})
    expect(await ports.tellChat!({ text: "Fix slide 2", display: "Fix" }, { onTurnFailed: () => {} })).toBe("handed")
    expect(sendMessage).toHaveBeenCalledWith("Fix slide 2")
    await expect(make({}, {}, { isError: true }).ports.tellChat!({ text: "x" })).rejects.toThrow("hostRefusedMessage")
  })

  it("chooseStyle and chooseTemplate tell the chat as the gallery does", async () => {
    const { ports, sendMessage } = make({})
    expect(await ports.chooseStyle!("ink")).toBe("handed")
    expect(await ports.chooseTemplate!("sample")).toBe("handed")
    expect(sendMessage.mock.calls).toEqual([
      ["Use the style \"ink\" for this deck (apply_style)."],
      ["Use the template \"sample\" for this deck."],
    ])
  })

  it("operations open the file or the folder, enabled as the deck says; none where the server opens nothing", async () => {
    const { ports, calls } = make({ open: { target: "file", name: "output.pptx" } })
    expect(ports.operations?.openFile?.enabled).toBe(true)
    expect(ports.operations?.openFolder?.enabled).toBe(false)
    expect(Object.keys(ports.operations ?? {}).sort()).toEqual(["openFile", "openFolder"])
    await ports.operations!.openFile!.run()
    await ports.operations!.openFolder!.run()
    expect(calls).toEqual([
      { action: "open", args: { deck_id: "decks/q3", target: "file" } },
      { action: "open", args: { deck_id: "decks/q3", target: "folder" } },
    ])
    expect(make({}, { open: null }).ports.operations).toBeUndefined()
  })
})
