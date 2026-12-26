// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { renderHook } from "@testing-library/react"
import type { RefObject } from "react"

const { createReview, downloadDeckPptx, fetchHtmlUrl, fetchStyleDetail, fetchStyles, fetchTemplates, putOutline, openInOs, mode } = vi.hoisted(() => ({
  createReview: vi.fn(), downloadDeckPptx: vi.fn(), fetchHtmlUrl: vi.fn(), fetchStyleDetail: vi.fn(), fetchStyles: vi.fn(), fetchTemplates: vi.fn(),
  putOutline: vi.fn(), openInOs: vi.fn(), mode: { local: false },
}))
vi.mock("@/services/deckService", () => ({ createReview, downloadDeckPptx, fetchHtmlUrl, fetchStyleDetail, fetchStyles, fetchTemplates, putOutline }))
vi.mock("@/services/localService", () => ({ openInOs }))
vi.mock("@/lib/mode", () => ({ get IS_LOCAL() { return mode.local } }))

import { surfaceStorage } from "@/lib/surfaceStorage"
import { intlWrapper } from "@/test/renderWithIntl"
import type { ChatPanelHandle } from "@/components/chat/ChatPanel"
import type { DeckDetail } from "@/services/deckService"
import en from "../../../messages/en.json"
import { buildCoverDoc } from "@/components/StyleSlidePreview"
import { agentOf, deckReadOf, snapshotOf, useDeckSurfacePorts, type DeckReadInput, type DeckSurfacePortsInput } from "./useDeckSurfacePorts"

const chatSend = vi.fn<ChatPanelHandle["sendMessage"]>()
const chatRef: RefObject<ChatPanelHandle | null> = { current: { insertAtCursor: vi.fn(), sendMessage: chatSend, focus: vi.fn() } }
const OPEN: DeckSurfacePortsInput = { deckId: "d1", canChat: true, isMobile: false, idToken: "tok", chatRef }
const wrapper = intlWrapper()
const submission = { note: "overall", comments: [{ name: "A", slide: "intro", rect: [0, 0, 10, 10] as [number, number, number, number], text: "bigger" }] }

const COMPOSE = {
  version: 1, viewBox: "0 0 1920 1080", bgFill: "", bgSvg: null,
  components: [{ class: "TitleText", bbox: { x: 1, y: 2, w: 3, h: 4 }, text: "Hello world", svg: "<g id='t'/>", changed: true }],
  blocks: [{ x: 0.1, y: 0.1, width: 0.5, height: 0.5 }],
}
function deck(change: Partial<DeckDetail> = {}): DeckDetail {
  return {
    deckId: "d1", name: "Deck", slideOrder: ["intro", "png", "html", "none"], pptxUrl: "https://s3/p.pptx", updatedAt: "",
    defsUrl: "https://s3/defs.json?sig=1",
    slides: [
      { slug: "intro", previewUrl: "https://s3/intro.png", composeUrl: "https://s3/compose/intro.json?sig=1", blockUrls: ["https://s3/b0.html"], updatedAt: "" },
      { slug: "png", previewUrl: "https://s3/png.png?sig=2", composeUrl: null, updatedAt: "" },
      { slug: "html", previewUrl: "https://s3/preview/html.html?sig=3", updatedAt: "" },
      { slug: "none", previewUrl: null, updatedAt: "" },
    ],
    ...change,
  }
}
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status })

describe("useDeckSurfacePorts", () => {
  beforeEach(() => {
    vi.clearAllMocks()
    mode.local = false
  })
  afterEach(() => { vi.unstubAllGlobals() })

  const ports = (input: Partial<DeckSurfacePortsInput> = {}) => renderHook(() => useDeckSurfacePorts({ ...OPEN, ...input }), { wrapper }).result.current.ports

  it("passes the API's notes through to the slide snapshot", () => {
    const input = deck({ slides: [{ ...deck().slides[0], notes: "Welcome" }] })
    expect(snapshotOf(input, null).slides[0].notes).toBe("Welcome")
    expect(snapshotOf(deck(), null).slides[0].notes).toBeNull()
  })

  it("submitComments creates the review through the API for the open deck", async () => {
    createReview.mockResolvedValue({ id: "20261101-102000-a1b2", message: "[review:20261101-102000-a1b2] …" })
    await expect(ports().submitComments!(submission)).resolves.toEqual({ id: "20261101-102000-a1b2", message: "[review:20261101-102000-a1b2] …" })
    expect(createReview).toHaveBeenCalledWith("d1", submission, "tok")
  })

  it("a failure of the API reaches the surface as the rejection", async () => {
    createReview.mockRejectedValue(new Error("boom"))
    await expect(ports().submitComments!(submission)).rejects.toThrow("boom")
  })

  it.each([
    ["no deck is open", { deckId: null }],
    ["the reader cannot chat with the deck", { canChat: false }],
    ["the window is phone-sized", { isMobile: true }],
  ])("leaves submitComments out when %s", (_why, change) => {
    expect(ports(change).submitComments).toBeUndefined()
  })

  it("tellChat is sent once the chat panel takes the message, passing the shown text and onTurnFailed", async () => {
    chatSend.mockResolvedValue(true)
    const onTurnFailed = vi.fn()
    await expect(ports().tellChat!({ text: "[review:1] fix", display: "Fix" }, { onTurnFailed })).resolves.toBe("sent")
    expect(chatSend).toHaveBeenCalledWith("[review:1] fix", { displayContent: "Fix", onTurnFailed })
  })

  it("tellChat throws chatRefused when the chat refuses the message", async () => {
    chatSend.mockResolvedValue(false)
    await expect(ports().tellChat!({ text: "fix" })).rejects.toThrow(en.decksPage.chatRefused)
  })

  it("saveOutline writes the outline through the API and never reports it replaced", async () => {
    putOutline.mockResolvedValue(undefined)
    await expect(ports().saveOutline!("# Deck\n", "# Old\n")).resolves.toEqual({ replaced: false })
    expect(putOutline).toHaveBeenCalledWith("d1", "# Deck\n", "tok")
  })

  it("a failed save reaches the surface as the rejection", async () => {
    putOutline.mockRejectedValue(new Error("denied"))
    await expect(ports().saveOutline!("# Deck\n", "")).rejects.toThrow("denied")
  })

  it("passes saveOutline on a phone too, the outline being drawn there", () => {
    expect(ports({ isMobile: true }).saveOutline).toBeDefined()
  })

  it.each([
    ["no deck is open", { deckId: null }],
    ["the reader cannot chat with the deck", { canChat: false }],
  ])("leaves saveOutline out when %s", (_why, change) => {
    expect(ports(change).saveOutline).toBeUndefined()
  })

  it("storage is the browser's, and the ports keep their identity between renders", () => {
    const { result, rerender } = renderHook((input: DeckSurfacePortsInput) => useDeckSurfacePorts(input), { initialProps: OPEN, wrapper })
    expect(result.current.ports.storage).toBe(surfaceStorage)
    const first = result.current.ports
    rerender({ ...OPEN })
    expect(result.current.ports).toBe(first)
    rerender({ ...OPEN, deckId: "d2" })
    expect(result.current.ports.submitComments).not.toBe(first.submitComments)
  })

  describe("loadSlide, one SlideContent per kind", () => {
    it("a compose payload with the deck's defs is SVG, the defs read once per URL", async () => {
      const fetch = vi.fn(async (url: string) => (url.includes("defs") ? json({ version: 1, defs: "<linearGradient id='g'/>" }) : json(COMPOSE)))
      vi.stubGlobal("fetch", fetch)
      const p = ports({ deck: deck() })
      const content = await p.loadSlide("intro", "s1")
      expect(content).toEqual({
        kind: "svg", stamp: "s1", viewBox: "0 0 1920 1080", bgFill: "#000", bgSvg: null, defs: "<linearGradient id='g'/>",
        parts: [{ svg: "<g id='t'/>", cls: "TitleText", bbox: { x: 1, y: 2, w: 3, h: 4 }, changed: true, chars: 11 }],
        blocks: [{ x: 0.1, y: 0.1, width: 0.5, height: 0.5 }],
      })
      await p.loadSlide("intro", "s2")
      expect(fetch.mock.calls.filter(([url]) => url.includes("defs"))).toHaveLength(1)
    })

    it("a preview of an HTML deck's slide is a frame, an image preview an image, nothing is no preview", async () => {
      const p = ports({ deck: deck() })
      await expect(p.loadSlide("png", "s")).resolves.toEqual({ kind: "image", stamp: "s", src: "https://s3/png.png?sig=2" })
      await expect(p.loadSlide("html", "s")).resolves.toEqual({ kind: "frame", stamp: "s", src: "https://s3/preview/html.html?sig=3" })
      await expect(p.loadSlide("none", "s")).resolves.toEqual({ kind: "none", reason: "no-preview" })
      await expect(p.loadSlide("gone", "s")).resolves.toEqual({ kind: "none", reason: "no-preview" })
    })

    it("a payload that cannot be read rejects with a reason a person can read", async () => {
      vi.stubGlobal("fetch", vi.fn(async (url: string) => (url.includes("defs") ? json({ version: 1, defs: "" }) : json({}, 404))))
      await expect(ports({ deck: deck() }).loadSlide("intro", "s1")).rejects.toThrow("Couldn't read the slide's preview (HTTP 404).")
      vi.stubGlobal("fetch", vi.fn(async (url: string) => (url.includes("defs") ? json({ version: 1, defs: "" }) : json({ version: 9 }))))
      await expect(ports({ deck: deck() }).loadSlide("intro", "s1")).rejects.toThrow(en.decksPage.previewMalformed)
    })

    it("loadBlocks pairs the block documents with the payload's boxes", async () => {
      vi.stubGlobal("fetch", vi.fn(async (url: string) => (url.includes("defs") ? json({ version: 1, defs: "" }) : json(COMPOSE))))
      const p = ports({ deck: deck() })
      await p.loadSlide("intro", "s1")
      await expect(p.loadBlocks!("intro", "s1")).resolves.toEqual([{ x: 0.1, y: 0.1, width: 0.5, height: 0.5, src: "https://s3/b0.html" }])
      // Lists of different builds are not paired.
      const other = ports({ deck: deck({ slides: [{ ...deck().slides[0], blockUrls: ["a", "b"] }] }) })
      await other.loadSlide("intro", "s1")
      await expect(other.loadBlocks!("intro", "s1")).resolves.toEqual([])
    })
  })

  describe("operations, by format and mode", () => {
    const html = deck({ outputFormat: "html", htmlUrl: "https://s3/html/d1/out.html?sig=1", pptxUrl: null })

    it("a PPTX on the AWS stack downloads with and without its notes", async () => {
      const op = ports({ deck: deck() }).operations!
      expect(Object.keys(op)).toEqual(["downloads"])
      expect(op.downloads!.map((d) => [d.id, d.enabled])).toEqual([["pptx", true], ["pptx-without-notes", true]])
      await op.downloads![1].run()
      expect(downloadDeckPptx).toHaveBeenCalledWith("d1", "tok", { withNotes: false })
    })

    it("notes built to Markdown make the download with notes not enabled", () => {
      const op = ports({ deck: deck({ speakerNotes: "markdown" }) }).operations!
      expect(op.downloads!.map((d) => [d.id, d.enabled])).toEqual([["pptx", false], ["pptx-without-notes", true]])
    })

    it("an HTML deck on the AWS stack presents, prints to PDF and downloads the HTML", async () => {
      const op = ports({ deck: html }).operations!
      expect(Object.keys(op).sort()).toEqual(["downloads", "present", "printPdf"])
      expect(op.downloads!.map((d) => d.id)).toEqual(["html"])
      const open = vi.spyOn(window, "open").mockReturnValue(null)
      await op.present!.run()
      expect(open).toHaveBeenCalledWith("/present/#d1", "_blank", "noopener")
      open.mockRestore()
    })

    it("PDF closes the tab it opened and rejects when no URL comes", async () => {
      const tab = { opener: {} as unknown, location: { replace: vi.fn() }, close: vi.fn() }
      vi.spyOn(window, "open").mockReturnValue(tab as unknown as Window)
      fetchHtmlUrl.mockRejectedValue(new Error("403"))
      await expect(ports({ deck: html }).operations!.printPdf!.run()).rejects.toThrow("403")
      expect(tab.close).toHaveBeenCalled()
      expect(tab.opener).toBeNull()
    })

    it("Local opens the folder and the file that was made", async () => {
      mode.local = true
      const pptx = ports({ deck: deck() }).operations!
      expect(Object.keys(pptx).sort()).toEqual(["openFile", "openFolder"])
      await pptx.openFile!.run()
      expect(openInOs).toHaveBeenCalledWith("d1", "output.pptx")
      await ports({ deck: html }).operations!.openFile!.run()
      expect(openInOs).toHaveBeenCalledWith("d1", "output.html")
      await pptx.openFolder!.run()
      expect(openInOs).toHaveBeenCalledWith("d1")
    })

    it("no deck, no operations; the speaker view only for a built HTML deck", () => {
      expect(ports().operations).toBeUndefined()
      expect(ports({ deck: deck() }).speaker).toBeUndefined()
      expect(ports({ deck: html }).speaker).toBeDefined()
    })
  })

  describe("art direction, styles and templates", () => {
    const STYLE = "<html><head><style>.slide{}</style></head><body><svg><symbol id=\"i\"/></svg><div class=\"slide cover\">1</div><div class=\"slide\">2</div></body></html>"
    const withArt = (artDirection: string | null) => deck({ specs: { brief: null, outline: null, artDirection } })

    it("loadArtDirection: a style's HTML is its slides, a document without slide marks one slide, anything else Markdown", async () => {
      const read = (art: string | null) => ports({ deck: withArt(art) }).loadArtDirection!("x")
      const slides = await read(STYLE)
      expect(slides).toMatchObject({ kind: "slides", stamp: snapshotOf(withArt(STYLE), null).artDirection })
      expect(slides.kind === "slides" && slides.parts.slides).toHaveLength(2)
      expect(slides.kind === "slides" && slides.parts.prelude).toContain("<symbol")
      await expect(read("<html><body><p>no marks</p></body></html>")).resolves.toMatchObject({
        kind: "slides", parts: { head: "", prelude: "", slides: ["<html><body><p>no marks</p></body></html>"] },
      })
      await expect(read("# Art direction\n")).resolves.toEqual({ kind: "markdown", stamp: snapshotOf(withArt("# Art direction\n"), null).artDirection, text: "# Art direction\n" })
      await expect(read(null)).resolves.toEqual({ kind: "none" })
    })

    it("listStyles: the visible styles, each with its cover from the list", async () => {
      fetchStyles.mockResolvedValue([
        { name: "lumina", description: "Bright", html: STYLE, hidden: false, kind: "builtin" },
        { name: "gone", description: "", html: STYLE, hidden: true, kind: "builtin" },
        { name: "bare", description: "", html: "", hidden: false, kind: "user" },
      ])
      await expect(ports().listStyles!()).resolves.toEqual([
        { name: "lumina", description: "Bright", kind: "builtin", cover: buildCoverDoc(STYLE) },
        { name: "bare", description: "", kind: "user" },
      ])
      expect(fetchStyles).toHaveBeenCalledWith("tok")
    })

    it("loadStyle: the display HTML as slides, the stored HTML when there is no other; nothing is a reason", async () => {
      fetchStyleDetail.mockResolvedValueOnce({ html: STYLE, fullHtml: "<p>stored</p>" })
      await expect(ports().loadStyle!("lumina")).resolves.toMatchObject({ slides: [expect.stringContaining("cover"), expect.any(String)] })
      expect(fetchStyleDetail).toHaveBeenCalledWith("lumina", "tok")
      fetchStyleDetail.mockResolvedValueOnce({ fullHtml: STYLE })
      await expect(ports().loadStyle!("lumina")).resolves.toMatchObject({ slides: expect.arrayContaining([expect.any(String)]) })
      fetchStyleDetail.mockResolvedValueOnce(null)
      await expect(ports().loadStyle!("lumina")).rejects.toThrow(en.decksPage.styleUnreadable)
    })

    it("listTemplates: the visible templates and the deck's own, by name, description and kind", async () => {
      fetchTemplates.mockResolvedValue([
        { name: "corporate", description: "Blue", kind: "builtin", theme_colors: {}, fonts: {}, layout_count: 3 },
        { name: "old", description: "", kind: "builtin", theme_colors: {}, fonts: {}, layout_count: 3, hidden: true },
        { name: "other", description: "", kind: "builtin", theme_colors: {}, fonts: {}, layout_count: 3, hidden: true },
      ])
      await expect(ports({ deck: deck({ template: "templates/old.pptx" }) }).listTemplates!()).resolves.toEqual([
        { name: "corporate", description: "Blue", kind: "builtin" },
        { name: "old", description: "", kind: "builtin" },
      ])
    })

    it("a style or a template chosen goes into the chat's input as a token; only for a reader who can chat", async () => {
      const insert = chatRef.current!.insertAtCursor as ReturnType<typeof vi.fn>
      await expect(ports().chooseStyle!("lumina")).resolves.toBe("inserted")
      await expect(ports().chooseTemplate!("my brand")).resolves.toBe("inserted")
      expect(insert.mock.calls).toEqual([["@style:lumina "], ["@template:\"my brand\" "]])
      const reader = ports({ canChat: false })
      expect(reader.chooseStyle).toBeUndefined()
      expect(reader.chooseTemplate).toBeUndefined()
      expect(reader.listStyles).toBeDefined()
      expect(ports({ idToken: "" }).listStyles).toBeUndefined()
    })

    it("openLink opens a tab that cannot reach this one", () => {
      const open = vi.fn()
      vi.stubGlobal("open", open)
      ports().openLink!("https://example.com/a")
      expect(open).toHaveBeenCalledWith("https://example.com/a", "_blank", "noopener,noreferrer")
    })
  })

  it("snapshotOf: stamps through previewIdentity, the art direction as a stamp, the HTML deck's build", () => {
    const snap = snapshotOf(deck({ specs: { brief: "b", outline: null, artDirection: "<html>" }, outputFormat: "html", htmlUrl: "https://s3/h.html?sig=9" }), "alice")
    expect(snap.slides.map((s) => [s.slug, s.stamp])).toEqual([
      ["intro", "https://s3/compose/intro.json"], ["png", "https://s3/png.png"], ["html", "https://s3/preview/html.html"], ["none", null],
    ])
    expect(snap).toMatchObject({ deckId: "d1", title: "Deck", owner: "alice", format: "html", brief: "b", outline: null, location: null, check: null })
    expect(snap.artDirection).toMatch(/^6-[0-9a-f]+$/)
    expect(snap.htmlDeck).toEqual({ playerSrc: "https://s3/h.html?sig=9", build: "https://s3/h.html" })
    expect(snapshotOf(deck(), null)).toMatchObject({ format: "pptx", artDirection: null, htmlDeck: null, slideSize: { width: 1920, height: 1080 } })
  })

  describe("deckReadOf", () => {
    const reload = () => {}
    const input = (change: Partial<DeckReadInput> = {}): DeckReadInput => ({
      snapshot: null, isNew: false, createdDeckId: null, activeDeckId: "d1", loadFailures: 0, loadError: "", reload, ...change,
    })

    it("ready once the deck is read", () => {
      const snap = snapshotOf(deck(), null)
      expect(deckReadOf(input({ snapshot: snap, loadFailures: 9 }))).toEqual({ status: "ready", deck: snap })
    })

    it("empty for a new deck, and for the deck made here while fewer than 5 readings failed", () => {
      expect(deckReadOf(input({ isNew: true, activeDeckId: "new", loadFailures: 7 })).status).toBe("empty")
      expect(deckReadOf(input({ createdDeckId: "d1", loadFailures: 4 })).status).toBe("empty")
      expect(deckReadOf(input({ createdDeckId: "d1", loadFailures: 5, loadError: "HTTP 404" }))).toEqual({ status: "failed", message: "HTTP 404", retry: reload })
    })

    it("loading for a deck opened from the list under 5 failures, failed with the reason and Reload at 5", () => {
      expect(deckReadOf(input({ loadFailures: 4 })).status).toBe("loading")
      expect(deckReadOf(input({ createdDeckId: "other", loadFailures: 0 })).status).toBe("loading")
      expect(deckReadOf(input({ loadFailures: 5, loadError: "HTTP 403" }))).toEqual({ status: "failed", message: "HTTP 403", retry: reload })
    })

    it("gives the same object while nothing is read, so the surface is not drawn again for nothing", () => {
      expect(deckReadOf(input())).toBe(deckReadOf(input()))
      expect(deckReadOf(input({ isNew: true }))).toBe(deckReadOf(input({ isNew: true })))
    })
  })

  it("agentOf keeps a phase that is one of the surface's tabs", () => {
    expect(agentOf(true, "outline")).toEqual({ busy: true, phase: "outline" })
    expect(agentOf(false, "artDirection")).toEqual({ busy: false, phase: "artDirection" })
    expect(agentOf(false, "translate")).toEqual({ busy: false, phase: null })
    expect(agentOf(true, null)).toEqual({ busy: true, phase: null })
  })
})
