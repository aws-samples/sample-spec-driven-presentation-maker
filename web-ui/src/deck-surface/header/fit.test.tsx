// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0

import { afterEach, describe, expect, it, vi } from "vitest"
import { screen } from "@testing-library/react"
import { renderWithIntl } from "@/test/renderWithIntl"
import type { DeckSnapshot } from "@/deck-surface/ports"
import { headerFits } from "./fit"
import { Header } from "./Header"

const ROW = { tabsTop: 8, tabsBottom: 36, controlsTop: 10, scrollWidth: 746, clientWidth: 746 }

describe("headerFits", () => {
  it("holds with the controls beside the tabs and nothing past the row", () => {
    expect(headerFits(ROW)).toBe(true)
  })

  it("does not hold with the controls under the tabs", () => {
    expect(headerFits({ ...ROW, controlsTop: 40 })).toBe(false)
    expect(headerFits({ ...ROW, controlsTop: 32 })).toBe(false)
    expect(headerFits({ ...ROW, controlsTop: 31 })).toBe(true)
  })

  it("does not hold with the row running past its box", () => {
    expect(headerFits({ ...ROW, scrollWidth: 810 })).toBe(false)
  })

  it("does not hold with the deck's name wider than its group's room", () => {
    expect(headerFits({ ...ROW, title: { scrollWidth: 180, clientWidth: 120 } })).toBe(false)
    expect(headerFits({ ...ROW, title: { scrollWidth: 120, clientWidth: 120 } })).toBe(true)
    expect(headerFits({ ...ROW, title: { scrollWidth: 121, clientWidth: 120.6 } })).toBe(true)
  })
})

const DECK: DeckSnapshot = {
  deckId: "d", title: "Quarterly review", location: "/decks/q", owner: null, format: "pptx",
  slideSize: { width: 1280, height: 720 }, slideShape: null, brief: null, outline: null, artDirection: null,
  template: null, slides: [], check: null, previewEnvironment: null, scriptWarnings: [], htmlDeck: null,
}

const TABS = {
  idBase: "s", tab: "brief" as const, onPick: () => {}, disabled: false,
  written: { brief: false, artDirection: false, outline: false }, slides: { done: 0, total: 0 }, held: [],
}

/**
 * Lays the header out as the browser would: the tablist on the first row, the controls at
 * `controlsTop` (or where `controlsTop` puts them for the header's attributes as they are).
 */
function layOut(controlsTop: number | ((header: HTMLElement) => number)) {
  vi.spyOn(Element.prototype, "getBoundingClientRect").mockImplementation(function (this: Element) {
    const top = this.getAttribute("role") === "tablist" ? 8
      : typeof controlsTop === "number" ? controlsTop : controlsTop(this.closest<HTMLElement>("[data-surface='header']")!)
    return { top, bottom: top + 28, left: 0, right: 100, width: 100, height: 28, x: 0, y: top, toJSON: () => ({}) } as DOMRect
  })
}

/** Has the header's row wrap, as it does at 480 px of the surface and narrower. */
function wrapRow() {
  const real = window.getComputedStyle.bind(window)
  vi.spyOn(window, "getComputedStyle").mockImplementation((el, pseudo) => {
    const style = real(el, pseudo)
    return el instanceof HTMLElement && el.dataset.surface === "header" ? ({ ...style, flexWrap: "wrap" } as CSSStyleDeclaration) : style
  })
}

const WRITTEN = { ...TABS, written: { brief: true, artDirection: true, outline: true }, slides: { done: 3, total: 5 } }

const header = () => document.querySelector<HTMLElement>("[data-surface='header']")!

describe("the header's tab words", () => {
  afterEach(() => { vi.restoreAllMocks() })

  it("stay while the row holds them", () => {
    layOut(10)
    renderWithIntl(<Header snapshot={DECK} tabs={TABS} operations={undefined} slot={<button type="button">x</button>} />)
    expect(header().dataset.tabWords).toBeUndefined()
  })

  it("give way where the controls go under the tabs; each tab keeps its name", () => {
    layOut(44)
    renderWithIntl(<Header snapshot={DECK} tabs={TABS} operations={undefined} slot={<button type="button">x</button>} />)
    expect(header().dataset.tabWords).toBe("hidden")
    const art = screen.getByRole("tab", { name: "Art direction" })
    expect(art.getAttribute("title")).toBe("Art direction")
    expect(art.querySelector("span")!.className).toContain("group-data-[tab-words=hidden]/header:sr-only")
    expect(header().className).toContain("group/header")
  })

  it("go before the deck's name is cut, and the name is cut only when that is not enough", () => {
    layOut(10)
    // The title group: 240 px of name in 200 px of room; 260 px of room once the words are gone.
    const group = (el: HTMLElement) => el.firstElementChild?.tagName === "H2"
    const room = { withoutWords: 260 }
    vi.spyOn(HTMLElement.prototype, "scrollWidth", "get").mockImplementation(function (this: HTMLElement) { return group(this) ? 240 : 0 })
    vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockImplementation(function (this: HTMLElement) {
      if (!group(this)) return 0
      return this.closest<HTMLElement>("[data-surface='header']")!.dataset.tabWords === "hidden" ? room.withoutWords : 200
    })
    const view = renderWithIntl(<Header snapshot={DECK} tabs={TABS} operations={undefined} />)
    expect(header().dataset.tabWords).toBe("hidden")
    expect(header().dataset.titleFit).toBeUndefined()
    room.withoutWords = 220
    view.rerender(<Header snapshot={{ ...DECK, title: "Quarterly review, second half" }} tabs={TABS} operations={undefined} />)
    expect(header().dataset.tabWords).toBe("hidden")
    expect(header().dataset.titleFit).toBe("cut")
    const name = screen.getByRole("heading", { name: "Quarterly review, second half" })
    expect(name.className).toContain("flex-none")
    expect(name.className).toContain("group-data-[title-fit=cut]/header:shrink")
  })

  it("give way to the tabs' marks before the deck's name, and the marks stay hidden only when that is what holds the row", () => {
    // The controls go beside the tabs once both the words and the marks are gone.
    layOut((h) => h.dataset.tabWords === "hidden" && h.dataset.tabMarks === "hidden" ? 10 : 44)
    const view = renderWithIntl(<Header snapshot={DECK} tabs={WRITTEN} operations={undefined} />)
    expect(header().dataset.tabWords).toBe("hidden")
    expect(header().dataset.tabMarks).toBe("hidden")
    expect(header().dataset.titleFit).toBeUndefined()
    const slides = screen.getByRole("tab", { name: "Slides, 3 of 5 slides" })
    expect(slides.querySelector("[aria-hidden='true'].tabular-nums")!.className).toContain("group-data-[tab-marks=hidden]/header:hidden")
    expect(screen.getByRole("tab", { name: "Brief: written" }).querySelector("[data-mark='done']")!.getAttribute("class"))
      .toContain("group-data-[tab-marks=hidden]/header:hidden")
    // Nothing holds the row: the marks come back and the name is cut.
    vi.restoreAllMocks()
    layOut(44)
    view.rerender(<Header snapshot={{ ...DECK, title: "Quarterly review, second half" }} tabs={WRITTEN} operations={undefined} />)
    expect(header().dataset.tabWords).toBe("hidden")
    expect(header().dataset.tabMarks).toBeUndefined()
    expect(header().dataset.titleFit).toBe("cut")
  })

  it("where the row wraps, leave the words to the stylesheet and hide the marks when that keeps the controls beside the tabs", () => {
    wrapRow()
    layOut((h) => h.dataset.tabMarks === "hidden" ? 10 : 44)
    renderWithIntl(<Header snapshot={DECK} tabs={WRITTEN} operations={undefined} slot={<button type="button">x</button>} />)
    expect(header().dataset.tabMarks).toBe("hidden")
    expect(header().dataset.tabWords).toBeUndefined()
    expect(header().dataset.titleFit).toBeUndefined()
  })

  it("where the row wraps and hiding the marks does not help, keep them", () => {
    wrapRow()
    layOut(44)
    renderWithIntl(<Header snapshot={DECK} tabs={WRITTEN} operations={undefined} slot={<button type="button">x</button>} />)
    expect(header().dataset.tabMarks).toBeUndefined()
    expect(header().dataset.tabWords).toBeUndefined()
    expect(header().dataset.titleFit).toBeUndefined()
  })

  it("are not measured before the header is laid out", () => {
    renderWithIntl(<Header snapshot={DECK} tabs={TABS} operations={undefined} />)
    expect(header().dataset.tabWords).toBeUndefined()
  })
})
