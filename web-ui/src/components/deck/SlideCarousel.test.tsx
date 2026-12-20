// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * The deck page's preview: one slide and its thumbnails on the Slides tab, the deck's
 * operations in the header, a slide asked for from a search result, the comment tool.
 */

import { beforeEach, describe, expect, it, vi } from "vitest"
import { act, fireEvent, screen, waitFor } from "@testing-library/react"
import { createRef } from "react"
import { renderWithIntl } from "@/test/renderWithIntl"
import { deckSnapshot } from "@/test/deckSnapshot"
import { PORT_SETS } from "@/deck-surface/testing/memoryPorts"
import { saveDrafts } from "@/deck-surface/comments/drafts"
import type { DeckPorts, DeckSnapshot, DeckSurfaceHandle, SurfaceState } from "@/deck-surface"
import { SlideCarousel } from "./SlideCarousel"

const HTML = { playerSrc: "https://bucket.s3.amazonaws.com/html/d1/abc.html?X-Amz-Signature=x", build: "https://bucket.s3.amazonaws.com/html/d1/abc.html" }
const STAMPS = { s1: "1", s2: "1", s3: "1" }
const htmlDeck = (change: Partial<DeckSnapshot> = {}) => deckSnapshot(STAMPS, { format: "html", htmlDeck: HTML, ...change })

function ports(): DeckPorts {
  const m = PORT_SETS[0].make()
  for (const slug of Object.keys(STAMPS)) m.slides.set(slug, { kind: "frame", stamp: "1", src: `https://bucket.s3.amazonaws.com/d1/${slug}.html` })
  return m.ports
}

type Props = Partial<React.ComponentProps<typeof SlideCarousel>>
function renderCarousel(props: Props = {}) {
  const p = ports()
  const view = renderWithIntl(<SlideCarousel snapshot={htmlDeck()} ports={p} deckId="d1" deckName="Deck" workflowPhase="slides" {...props} />)
  return { ...view, rerender: (next: Props) => view.rerender(<SlideCarousel snapshot={htmlDeck()} ports={p} deckId="d1" deckName="Deck" workflowPhase="slides" {...props} {...next} />) }
}
const player = () => document.querySelector<HTMLIFrameElement>('iframe[title="HTML deck: Deck"]')
const tab = (name: RegExp) => screen.getByRole("tab", { name })

describe("SlideCarousel — the Slides tab", () => {
  it("shows one slide and a thumbnail per slide; there is no grid or view toggle", () => {
    renderCarousel()
    expect(screen.getByText("1 / 3")).toBeTruthy()
    expect(screen.getAllByRole("button", { name: /^Slide \d: / })).toHaveLength(3)
    expect(screen.queryByRole("button", { name: /Grid view|Full size view/ })).toBeNull()
  })

  it("a thumbnail moves the HTML deck's player to that slide (reveal.js index n-1)", () => {
    renderCarousel()
    expect(player()!.getAttribute("src")).toBe(HTML.playerSrc)
    fireEvent.click(screen.getByRole("button", { name: "Slide 3: s3" }))
    expect(player()!.getAttribute("src")).toBe(`${HTML.playerSrc}#/2`)
  })

  it("← → move between slides", () => {
    renderCarousel()
    fireEvent.keyDown(document.body, { key: "ArrowRight" })
    expect(screen.getByText("2 / 3")).toBeTruthy()
    fireEvent.keyDown(document.body, { key: "ArrowLeft" })
    expect(screen.getByText("1 / 3")).toBeTruthy()
  })

  it("a deck without a slide to show has the waiting animation", () => {
    renderCarousel({ snapshot: deckSnapshot({ s1: null }) })
    expect(screen.getByText("Composing slides…")).toBeTruthy()
  })

  it("warns next to Present when slide scripts reach outside the deck; nothing without warnings", () => {
    const view = renderCarousel({ snapshot: htmlDeck({ scriptWarnings: [{ slug: "s2", kinds: ["external-url"] }] }) })
    expect(screen.getByText("External access")).toBeTruthy()
    expect(screen.getByRole("button", { name: "Present in a new tab" })).toBeTruthy()
    view.rerender({ snapshot: htmlDeck() })
    expect(screen.queryByText("External access")).toBeNull()
  })

  it("the deck's operations show on the Slides tab only", () => {
    renderCarousel()
    expect(screen.getByRole("button", { name: "Download PPTX" })).toBeTruthy()
    fireEvent.click(tab(/Brief/))
    expect(screen.queryByRole("button", { name: "Download PPTX" })).toBeNull()
  })

  it("tells the page the tab, the slide and the comments not sent; showComments goes to the Slides tab", () => {
    const states: SurfaceState[] = []
    const handle = createRef<DeckSurfaceHandle>()
    renderCarousel({ onState: (s) => states.push(s), ref: handle })
    expect(states.at(-1)).toEqual({ tab: "slides", slide: "s1", unsentComments: 0, outlineDirty: false, dragging: false })
    fireEvent.click(tab(/Brief/))
    expect(states.at(-1)?.tab).toBe("brief")
    act(() => handle.current!.showComments())
    expect(states.at(-1)?.tab).toBe("slides")
  })
})

describe("SlideCarousel — a slide asked for from a search result (reveal)", () => {
  it("asked before the deck is read: that slide is shown once it is, and onRevealed is called once", () => {
    const onRevealed = vi.fn()
    const view = renderCarousel({ snapshot: null, ports: null, reveal: { slug: "s2", seq: 1 }, onRevealed, workflowPhase: null })
    expect(onRevealed).not.toHaveBeenCalled()
    view.rerender({ snapshot: htmlDeck(), ports: ports() })
    expect(tab(/Slides/).getAttribute("aria-selected")).toBe("true")
    expect(screen.getByText("2 / 3")).toBeTruthy()
    expect(player()!.getAttribute("src")).toBe(`${HTML.playerSrc}#/1`)
    expect(onRevealed).toHaveBeenCalledTimes(1)
    expect(onRevealed).toHaveBeenCalledWith(1)
    view.rerender({ snapshot: htmlDeck({ title: "Deck" }), ports: ports() })
    expect(onRevealed).toHaveBeenCalledTimes(1)
  })

  it("asked on a phone while the chat tab is shown: shown when the preview tab opens (the preview mounts with it)", () => {
    const onRevealed = vi.fn()
    // The phone's chat tab does not mount the preview; opening the preview tab mounts it with the request.
    renderCarousel({ reveal: { slug: "s3", seq: 4 }, onRevealed, workflowPhase: "brief" })
    expect(tab(/Slides/).getAttribute("aria-selected")).toBe("true")
    expect(screen.getByText("3 / 3")).toBeTruthy()
    expect(onRevealed).toHaveBeenCalledWith(4)
  })

  it("switches to the Slides tab while another tab is shown", () => {
    const view = renderCarousel()
    fireEvent.click(tab(/Brief/))
    view.rerender({ reveal: { slug: "s2", seq: 2 } })
    expect(tab(/Slides/).getAttribute("aria-selected")).toBe("true")
    expect(screen.getByText("2 / 3")).toBeTruthy()
  })

  it("a slug the deck does not have is dropped, and onRevealed is still called", () => {
    const onRevealed = vi.fn()
    const view = renderCarousel()
    fireEvent.click(tab(/Brief/))
    view.rerender({ reveal: { slug: "gone", seq: 3 }, onRevealed })
    expect(tab(/Brief/).getAttribute("aria-selected")).toBe("true")
    expect(onRevealed).toHaveBeenCalledWith(3)
  })
})

describe("SlideCarousel — chat button", () => {
  it("offers to reopen the closed chat sheet and has no button while it is open", () => {
    const onOpenChat = vi.fn()
    const view = renderCarousel({ onOpenChat })
    fireEvent.click(screen.getByRole("button", { name: "Open chat" }))
    expect(onOpenChat).toHaveBeenCalledTimes(1)
    view.rerender({ onOpenChat: undefined })
    expect(screen.queryByRole("button", { name: "Open chat" })).toBeNull()
  })
})

describe("SlideCarousel — comment tool", () => {
  beforeEach(() => { localStorage.clear() })

  /** The comment tool is there with the ports to send comments through (submitComments, tellChat). */
  function renderWithReview(enabled = true, snapshot: DeckSnapshot = htmlDeck(), p: DeckPorts = ports()) {
    return renderWithIntl(
      <SlideCarousel snapshot={snapshot} ports={enabled ? p : { ...p, submitComments: undefined }} deckId="d1" deckName="Deck" workflowPhase="slides" />,
    )
  }
  const toolButton = () => screen.getByTitle("Comment on the slides (C)")
  const layers = () => document.querySelectorAll("[data-review-layer]")

  it("renders no comment tool and no tray without the ports to send comments", () => {
    const p = ports()
    renderCarousel({ ports: { ...p, submitComments: undefined, tellChat: undefined } })
    expect(screen.queryByTitle("Comment on the slides (C)")).toBeNull()
    expect(document.querySelector("[data-review-tray]")).toBeNull()
  })

  it("counts the comments not sent for the page, and showComments opens the tray on the Slides tab", () => {
    const p = ports()
    saveDrafts(p.storage!, "d1", { seq: 2, frames: [{ name: "A", slide: "s1", rect: [0, 0, 10, 10], text: "bigger" }, { name: "B", slide: "gone", rect: [0, 0, 10, 10], text: "" }] })
    const states: SurfaceState[] = []
    const handle = createRef<DeckSurfaceHandle>()
    renderWithIntl(<SlideCarousel snapshot={htmlDeck()} ports={p} deckId="d1" deckName="Deck" workflowPhase="slides" onState={(s) => states.push(s)} ref={handle} />)
    // Only comments on a slide the deck has count (what the tray sends).
    expect(states.at(-1)?.unsentComments).toBe(1)
    const tray = document.querySelector<HTMLElement>("[data-review-tray]")!
    expect(tray.dataset.open).toBe("false")
    fireEvent.click(tab(/Brief/))
    act(() => handle.current!.showComments())
    expect(states.at(-1)?.tab).toBe("slides")
    expect(tray.dataset.open).toBe("true")
  })

  it("a comment chosen in the tray brings its slide onto the stage", () => {
    const p = ports()
    saveDrafts(p.storage!, "d1", { seq: 1, frames: [{ name: "A", slide: "s3", rect: [0, 0, 10, 10], text: "bigger" }] })
    renderWithReview(true, deckSnapshot(STAMPS), p)
    expect(screen.getByText("1 / 3")).toBeTruthy()
    fireEvent.click(screen.getByRole("button", { name: "Show frames" }))
    fireEvent.click(screen.getByRole("button", { name: "Comment A" }))
    expect(screen.getByText("3 / 3")).toBeTruthy()
  })

  it("C toggles the tool", () => {
    renderWithReview()
    expect(toolButton().getAttribute("aria-pressed")).toBe("false")
    fireEvent.keyDown(window, { key: "c" })
    expect(toolButton().getAttribute("aria-pressed")).toBe("true")
    fireEvent.keyDown(window, { key: "c" })
    expect(toolButton().getAttribute("aria-pressed")).toBe("false")
  })

  it("an HTML deck shows the stage slide's still preview instead of the player while the tool is on", async () => {
    renderWithReview()
    expect(player()).not.toBeNull()
    expect(layers()).toHaveLength(0)
    fireEvent.click(toolButton())
    expect(player()).toBeNull()
    expect(layers()).toHaveLength(1)
    await waitFor(() => expect(document.querySelector('iframe[sandbox=""]')?.getAttribute("src")).toBe("https://bucket.s3.amazonaws.com/d1/s1.html"))
    fireEvent.keyDown(window, { key: "Escape" })
    expect(player()).not.toBeNull()
  })

  it("the slide's hover button turns the tool on (PPTX)", () => {
    renderWithReview(true, deckSnapshot(STAMPS))
    expect(layers()).toHaveLength(1)
    fireEvent.click(screen.getByTitle("Comment on this slide (C)"))
    expect(toolButton().getAttribute("aria-pressed")).toBe("true")
    expect(screen.queryAllByTitle("Comment on this slide (C)")).toHaveLength(0)
  })

  it("the hover button over the HTML player: the box around the player marks the hover", () => {
    renderWithReview()
    const cta = screen.getByTitle("Comment on this slide (C)")
    const slide = player()!.closest(".group\\/slide")!
    const zone = slide.parentElement!
    expect(slide.hasAttribute("data-hover")).toBe(false)
    fireEvent.mouseEnter(zone)
    expect(slide.hasAttribute("data-hover")).toBe(true)
    fireEvent.mouseLeave(zone)
    expect(slide.hasAttribute("data-hover")).toBe(false)
    fireEvent.click(cta)
    expect(toolButton().getAttribute("aria-pressed")).toBe("true")
    expect(player()).toBeNull()
  })

  it("shows no tool when the provider is disabled", () => {
    renderWithReview(false)
    expect(screen.queryByTitle("Comment on the slides (C)")).toBeNull()
    fireEvent.keyDown(window, { key: "c" })
    expect(layers()).toHaveLength(0)
  })
})

describe("SlideCarousel — the Brief and Art direction tabs are the deck surface's", () => {
  it("the Brief tab draws the brief with the list of its headings", () => {
    renderCarousel({ snapshot: htmlDeck({ brief: "# Brief\n\n## Audience\n\ntext\n\n## Goal\n\nmore\n" }) })
    fireEvent.click(tab(/Brief/))
    expect(screen.getByRole("navigation", { name: "In this brief" })).toBeTruthy()
    expect(screen.getByText("specs/brief.md")).toBeTruthy()
  })

  it("the Art direction tab draws the gallery, and the root says whether it reads as a page", async () => {
    const { container } = renderCarousel()
    const root = container.querySelector("[data-deck-surface]")!
    expect(root.getAttribute("data-layout")).toBe("compact")
    expect(root.className).toContain("group/surface")
    expect(container.querySelector("[data-art-panel]")?.hasAttribute("hidden")).toBe(true)
    fireEvent.click(tab(/Art direction/))
    const panel = container.querySelector("[data-art-panel]")!
    expect(panel.hasAttribute("hidden")).toBe(false)
    expect(panel.getAttribute("data-art-panel")).toBe("gallery")
  })
})
