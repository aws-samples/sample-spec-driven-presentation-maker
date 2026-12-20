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

/** Lays the header out as the browser would: the tablist on the first row, the controls at `controlsTop`. */
function layOut(controlsTop: number) {
  vi.spyOn(Element.prototype, "getBoundingClientRect").mockImplementation(function (this: Element) {
    const top = this.getAttribute("role") === "tablist" ? 8 : controlsTop
    return { top, bottom: top + 28, left: 0, right: 100, width: 100, height: 28, x: 0, y: top, toJSON: () => ({}) } as DOMRect
  })
}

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

  it("are not measured before the header is laid out", () => {
    renderWithIntl(<Header snapshot={DECK} tabs={TABS} operations={undefined} />)
    expect(header().dataset.tabWords).toBeUndefined()
  })
})
