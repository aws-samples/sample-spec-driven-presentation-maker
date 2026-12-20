// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * The deck surface's notice on the deck page: SlideCarousel holds it (its root stands in for
 * the surface's root), and the comment tool's provider inside it shows its notices there.
 */

import { beforeEach, describe, expect, it } from "vitest"
import { fireEvent, screen } from "@testing-library/react"
import { renderWithIntl } from "@/test/renderWithIntl"
import { deckSnapshot } from "@/test/deckSnapshot"
import { PORT_SETS } from "@/deck-surface/testing/memoryPorts"
import { saveDrafts } from "@/deck-surface/comments/drafts"
import { SlideCarousel } from "./SlideCarousel"

const snapshot = deckSnapshot({ intro: "1", sales: "1" })

/** The deck page's preview with one comment waiting (A on intro), its tray open. */
function renderPage() {
  const ports = PORT_SETS[0].make().ports
  saveDrafts(ports.storage!, "d1", { seq: 1, frames: [{ name: "A", slide: "intro", rect: [10, 10, 200, 100], text: "bigger" }] })
  const view = renderWithIntl(
    <div data-testid="preview" className="h-full">
      <SlideCarousel snapshot={snapshot} ports={ports} deckId="d1" deckName="Deck" workflowPhase="slides" />
    </div>,
  )
  fireEvent.click(screen.getByRole("button", { name: "Show frames" }))
  return view
}
const deleteInTray = () => {
  const row = document.querySelector<HTMLElement>('[data-review-tray-row="A"]')!
  fireEvent.click(row.querySelector("button")!)
}
const rows = () => [...document.querySelectorAll("[data-review-tray-row]")].map((row) => row.getAttribute("data-review-tray-row"))

describe("SlideCarousel holds the deck surface's notice", () => {
  beforeEach(() => { localStorage.clear() })

  it("adds nothing to the preview until there is a notice", () => {
    renderPage()
    expect(document.querySelector("[data-surface-notices]")).toBeNull()
    expect(document.querySelector(".surface-notice-anchor")).toBeNull()
  })

  it("a deleted comment's Undo is a button in the preview, and it puts the comment back", () => {
    renderPage()
    deleteInTray()
    const notice = document.querySelector<HTMLElement>("[data-surface-notice]")!
    expect(notice.textContent).toContain("Deleted A")
    expect(screen.getByTestId("preview").contains(notice)).toBe(true)
    // The last thing in the carousel's root: it lies on the root's bottom edge.
    expect(screen.getByTestId("preview").firstElementChild!.lastElementChild).toBe(notice.closest(".surface-notice-anchor"))
    expect(rows()).toEqual([])
    fireEvent.click(screen.getByRole("button", { name: "Undo" }))
    expect(rows()).toEqual(["A"])
    expect(document.querySelector("[data-surface-notice]")).toBeNull()
  })

  it("the notice stays through a change of tab", () => {
    renderPage()
    deleteInTray()
    fireEvent.click(screen.getAllByRole("tab")[0])
    expect(document.querySelector("[data-surface-notice]")).not.toBeNull()
  })
})
