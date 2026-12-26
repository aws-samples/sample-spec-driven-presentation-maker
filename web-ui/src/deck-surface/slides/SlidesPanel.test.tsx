// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0

import { afterEach, describe, expect, it, vi } from "vitest"
import { act, fireEvent, screen, waitFor, within } from "@testing-library/react"
import { useState } from "react"
import { renderWithIntl } from "@/test/renderWithIntl"
import { PORT_SETS, type MemoryPorts } from "@/deck-surface/testing/memoryPorts"
import type { DeckPorts, DeckSnapshot, SpeakerPort } from "@/deck-surface/ports"
import { NoticeProvider } from "@/deck-surface/ui/Notice"
import { SlidesPanel } from "./SlidesPanel"

const OUTLINE = "- [cover] Domains come back\n- [why] Why it matters\n"

function snapshot(stamps: Record<string, string | null>, change: Partial<DeckSnapshot> = {}): DeckSnapshot {
  return {
    deckId: "d1", title: "Deck", location: null, owner: null, format: "pptx",
    slideSize: { width: 1920, height: 1080 }, slideShape: null, brief: null, outline: OUTLINE, artDirection: null, template: null,
    slides: Object.entries(stamps).map(([slug, stamp]) => ({ slug, built: null, stamp })),
    check: null, previewEnvironment: null, scriptWarnings: [], htmlDeck: null, ...change,
  }
}

/** The surface's root, in short: the selected slide lives above the panel (DeckSurface holds it). */
function Root({ snap, ports, first = "cover" }: { snap: DeckSnapshot; ports: DeckPorts; first?: string }) {
  const [selected, setSelected] = useState<string | null>(first)
  return (
    <div data-deck-surface="">
      <NoticeProvider>
        <SlidesPanel snapshot={snap} ports={ports} active selected={selected} onSelect={setSelected} revealed={0} />
      </NoticeProvider>
      <input aria-label="field" />
    </div>
  )
}

const image = (slug: string) => ({ kind: "image" as const, stamp: "1", src: `https://x/${slug}.png` })

describe.each(PORT_SETS)("SlidesPanel ($name ports)", ({ make }) => {
  let m: MemoryPorts
  afterEach(() => { vi.restoreAllMocks() })

  function mount(snap = snapshot({ cover: "1", why: "1", extra: "1" }), ports?: Partial<DeckPorts>) {
    m = make()
    for (const slug of ["cover", "why", "extra"]) m.slides.set(slug, image(slug))
    const all = { ...m.ports, ...ports }
    const view = renderWithIntl(<Root snap={snap} ports={all} />)
    return { ...view, rerender: (next: DeckSnapshot) => view.rerender(<Root snap={next} ports={all} />) }
  }
  const stageLabel = () => screen.getAllByRole("img").find((el) => el.closest("[data-review-slide], .group\\/slide"))

  it("shows one slide with its place, its title from the saved outline and its slug", async () => {
    mount()
    await waitFor(() => expect(stageLabel()?.getAttribute("aria-label")).toBe("Domains come back"))
    expect(screen.getByText("1 / 3")).toBeTruthy()
    expect(screen.getByText("cover")).toBeTruthy()
    expect(stageLabel()!.querySelector("img")!.getAttribute("src")).toBe("https://x/cover.png")
  })

  it("a slug the outline does not name is the title, and is not shown twice", async () => {
    const view = mount()
    fireEvent.click(screen.getByRole("button", { name: "Slide 3: extra" }))
    await waitFor(() => expect(stageLabel()?.getAttribute("aria-label")).toBe("extra"))
    expect(within(view.container).getAllByText("extra")).toHaveLength(2) // the stage row and the thumbnail's caption
  })

  it("has a thumbnail per slide, the current one marked, read one at a time", async () => {
    mount()
    const thumbs = ["Slide 1: Domains come back", "Slide 2: Why it matters", "Slide 3: extra"].map((name) => screen.getByRole("button", { name }))
    expect(thumbs[0].getAttribute("aria-current")).toBe("true")
    expect(thumbs[1].getAttribute("aria-current")).toBeNull()
    await waitFor(() => expect(m.calls.filter((c) => c.port === "loadSlide").map((c) => c.args[0])).toEqual(["cover", "why", "extra"]))
    fireEvent.click(thumbs[1])
    expect(thumbs[1].getAttribute("aria-current")).toBe("true")
  })

  it("leaves the notes control out for hosts without notes support", () => {
    mount()
    expect(screen.queryByRole("button", { name: "Speaker notes" })).toBeNull()
  })

  it("keeps PPTX notes hidden until requested and follows the selected slide as plain text", () => {
    const snap = snapshot({ cover: "1", why: "1", extra: "1" })
    snap.slides[0].notes = "<b>Hello</b>"
    snap.slides[1].notes = "  "
    snap.slides[2].notes = null
    mount(snap)
    expect(screen.queryByText("<b>Hello</b>")).toBeNull()
    fireEvent.click(screen.getByRole("button", { name: "Speaker notes" }))
    expect(screen.getByText("<b>Hello</b>")).toBeTruthy()
    fireEvent.keyDown(document.body, { key: "ArrowRight" })
    expect(screen.queryByText("<b>Hello</b>")).toBeNull()
    expect(screen.getByText("No speaker notes")).toBeTruthy()
    fireEvent.click(screen.getByRole("button", { name: "Next slide" }))
    expect(screen.getByText("No speaker notes")).toBeTruthy()
    fireEvent.keyDown(document.body, { key: "s" })
    expect(screen.queryByText("No speaker notes")).toBeNull()
  })

  it("← → move between slides, not from a field", async () => {
    mount()
    fireEvent.keyDown(document.body, { key: "ArrowRight" })
    expect(screen.getByText("2 / 3")).toBeTruthy()
    fireEvent.keyDown(screen.getByRole("textbox", { name: "field" }), { key: "ArrowRight" })
    expect(screen.getByText("2 / 3")).toBeTruthy()
    fireEvent.keyDown(document.body, { key: "ArrowLeft" })
    fireEvent.keyDown(document.body, { key: "ArrowLeft" })
    expect(screen.getByText("1 / 3")).toBeTruthy()
    fireEvent.click(screen.getByRole("button", { name: "Next slide" }))
    expect(screen.getByText("2 / 3")).toBeTruthy()
  })

  it("a slide that cannot be read says so with the reason and Retry", async () => {
    let fail = true
    mount(undefined, {
      loadSlide: async (slug, stamp) => {
        m.calls.push({ port: "loadSlide", args: [slug, stamp] })
        if (slug === "cover" && fail) throw new Error("HTTP 500")
        return image(slug)
      },
    })
    expect(await screen.findByText("Couldn't read this slide")).toBeTruthy()
    expect(screen.getByText("HTTP 500")).toBeTruthy()
    fail = false
    fireEvent.click(screen.getByRole("button", { name: "Retry" }))
    await waitFor(() => expect(stageLabel()?.getAttribute("aria-label")).toBe("Domains come back"))
  })

  it("blocks changed on their way: the picture stays and the line under the slide says so", async () => {
    const svg = {
      kind: "svg" as const, stamp: "1", viewBox: "0 0 1920 1080", bgFill: "#ffffff", bgSvg: null, defs: "",
      parts: [{ svg: "<rect/>", cls: null, bbox: null, changed: false, chars: 0 }],
      blocks: [{ x: 0, y: 0, width: 0.5, height: 0.5 }],
    }
    const loadSlide = async () => svg
    const view = mount(snapshot({ cover: "1" }), { loadSlide, loadBlocks: async () => ({ changed: true as const }) })
    expect(await screen.findByText("Showing the slide's preview image.")).toBeTruthy()
    view.unmount()
    mount(snapshot({ cover: "1" }), { loadSlide, loadBlocks: async () => [{ x: 0, y: 0, width: 0.5, height: 0.5, srcDoc: "<p>hi</p>" }] })
    await waitFor(() => expect(document.querySelector("[data-html-block]")).not.toBeNull())
    expect(screen.queryByText("Showing the slide's preview image.")).toBeNull()
  })

  it("a slide without a preview says so", async () => {
    mount(snapshot({ cover: null, why: "1" }))
    expect(await screen.findByText("No preview yet")).toBeTruthy()
  })

  it("3 slides change at once: the stage goes to the last of them in the outline's order", async () => {
    const view = mount()
    await waitFor(() => expect(stageLabel()).toBeTruthy())
    view.rerender(snapshot({ cover: "1", why: "2", extra: "2" }))
    await waitFor(() => expect(screen.getByText("3 / 3")).toBeTruthy())
  })

  it("a change within 3 s of the reader's choice does not move the stage", async () => {
    const view = mount()
    fireEvent.click(screen.getByRole("button", { name: "Slide 2: Why it matters" }))
    view.rerender(snapshot({ cover: "1", why: "1", extra: "2" }))
    await act(async () => {})
    expect(screen.getByText("2 / 3")).toBeTruthy()
  })
})

describe("SlidesPanel with an HTML deck", () => {
  const html = snapshot({ cover: "1", why: "1" }, { format: "html", htmlDeck: { playerSrc: "https://x/deck.html?sig=1", build: "https://x/deck.html" } })

  it("plays the deck on the stage; the speaker view opens from its button and S", () => {
    const m = PORT_SETS[0].make()
    const speaker: SpeakerPort = { open: vi.fn(), update: vi.fn(), close: vi.fn() }
    const view = renderWithIntl(<Root snap={html} ports={{ ...m.ports, speaker }} />)
    expect(view.container.querySelector('iframe[title="HTML deck: Deck"]')?.getAttribute("sandbox")).toBe("allow-scripts allow-popups allow-popups-to-escape-sandbox")
    fireEvent.click(screen.getByRole("button", { name: "Speaker view" }))
    expect(screen.queryByRole("button", { name: "Speaker notes" })).toBeNull()
    expect(speaker.open).toHaveBeenCalledTimes(1)
    fireEvent.keyDown(document.body, { key: "s" })
    expect(speaker.open).toHaveBeenCalledTimes(2)
    expect(screen.getByText("speaker view")).toBeTruthy()
    view.unmount()
    expect(speaker.close).toHaveBeenCalled()
  })

  it("has no speaker view without the port, and says when it could not open", async () => {
    const m = PORT_SETS[1].make()
    renderWithIntl(<Root snap={html} ports={m.ports} />)
    expect(screen.queryByRole("button", { name: "Speaker view" })).toBeNull()
  })

  it("a refused window is the surface's notice", async () => {
    const m = PORT_SETS[0].make()
    const speaker: SpeakerPort = { open: () => { throw new Error("no") }, update: vi.fn(), close: vi.fn() }
    renderWithIntl(<Root snap={html} ports={{ ...m.ports, speaker }} />)
    fireEvent.click(screen.getByRole("button", { name: "Speaker view" }))
    await waitFor(() => expect(document.querySelector("[data-surface='notice']")?.textContent).toContain("Couldn't open the speaker view"))
  })
})
