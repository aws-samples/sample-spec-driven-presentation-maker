// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0

import { describe, expect, it, vi } from "vitest"
import { fireEvent, screen } from "@testing-library/react"
import { renderWithIntl } from "@/test/renderWithIntl"
import type { DeckPorts, DeckRead, Placement } from "@/deck-surface"
import { PendingSurface } from "./PendingSurface"
import { toSnapshot } from "./ports"
import { deckPayload } from "./testing/fixtures"

const ports: DeckPorts = { loadSlide: vi.fn() }
const ready: DeckRead = { status: "ready", deck: toSnapshot(deckPayload()) }
const content: Placement = { height: "content", wide: false, active: true }

function draw(read: DeckRead, placement: Placement = content, locale: "en" | "ja" = "en") {
  const view = renderWithIntl(
    <PendingSurface read={read} ports={ports} placement={placement} headerSlot={<button type="button">chrome</button>} />,
    { locale },
  )
  const root = view.container.querySelector<HTMLElement>('[data-surface="root"]')!
  return { ...view, root }
}

describe("the stand-in surface", () => {
  it.each<[string, DeckRead]>([
    ["loading", { status: "loading" }],
    ["failed", { status: "failed", message: "Could not load the deck: gone" }],
    ["ready", ready],
    ["empty", { status: "empty" }],
  ])("writes the root's attributes and keeps the header slot when %s", (state, read) => {
    const { root } = draw(read)
    expect(root.dataset).toMatchObject({ placement: "content", layout: "compact", state })
    expect(root.dataset.collapsed).toBeUndefined()
    expect(screen.getByRole("button", { name: "chrome" })).toBeTruthy()
  })

  it("is placed as it is given: content wide, or fill", () => {
    expect(draw(ready, { height: "content", wide: true }).root.dataset).toMatchObject({ placement: "content", layout: "wide" })
    expect(draw(ready, { height: "fill" }).root.dataset).toMatchObject({ placement: "fill", layout: "compact" })
  })

  it("says it is loading the deck, under the word Deck", () => {
    draw({ status: "loading" })
    expect(screen.getByRole("heading").textContent).toBe("Deck")
    expect(screen.getByRole("status").textContent).toBe("Loading the deck…")
  })

  it("says why it failed, and offers to try again only with a retry", () => {
    const retry = vi.fn()
    const { unmount } = draw({ status: "failed", message: "Could not load the deck: gone" })
    expect(screen.getByRole("alert").textContent).toBe("Could not load the deck: gone")
    expect(screen.queryByRole("button", { name: "Try again" })).toBeNull()
    unmount()
    draw({ status: "failed", message: "gone", retry })
    fireEvent.click(screen.getByRole("button", { name: "Try again" }))
    expect(retry).toHaveBeenCalledTimes(1)
  })

  it("shows the deck's title, the outline's slide count and that it is a preview", () => {
    draw(ready)
    expect(screen.getByRole("heading").textContent).toBe("Q3 review")
    expect(screen.getByText("2 slides in the outline")).toBeTruthy()
    expect(screen.getByText("This is a preview of the new deck viewer. Its tabs are not here yet.")).toBeTruthy()
  })

  it("names a deck without a title by its location, else its id", () => {
    const { unmount } = draw({ status: "ready", deck: toSnapshot(deckPayload({ name: null, deck_id: "work/decks/q3" })) })
    expect(screen.getByRole("heading").textContent).toBe("q3")
    unmount()
    draw({ status: "ready", deck: toSnapshot(deckPayload({ name: null, open: null, deck_id: "d-41" })) })
    expect(screen.getByRole("heading").textContent).toBe("d-41")
  })

  it("says a problem with the following, and offers to try again once it has stopped", () => {
    const retry = vi.fn()
    const { unmount } = draw({ ...ready, problem: { kind: "stale", message: "The deck could not be read again." } } as DeckRead)
    expect(screen.getByRole("status").textContent).toBe("The deck could not be read again.")
    expect(screen.queryByRole("button", { name: "Try again" })).toBeNull()
    unmount()
    draw({ ...ready, problem: { kind: "stopped", message: "Stopped following the deck.", retry } } as DeckRead)
    fireEvent.click(screen.getByRole("button", { name: "Try again" }))
    expect(retry).toHaveBeenCalledTimes(1)
  })

  it("collapsed, draws the header row alone", () => {
    const { root } = draw(ready, { height: "content", wide: false, collapsed: true })
    expect(root.dataset.collapsed).toBe("true")
    expect(screen.getByRole("heading").textContent).toBe("Q3 review")
    expect(screen.getByRole("button", { name: "chrome" })).toBeTruthy()
    expect(screen.queryByText("2 slides in the outline")).toBeNull()
    expect(root.children).toHaveLength(1)
  })

  it("says the same in Japanese", () => {
    draw(ready, content, "ja")
    expect(screen.getByText("アウトラインのスライド 2 枚")).toBeTruthy()
    expect(screen.getByText("新しいデッキビューアの試作です。タブはまだありません。")).toBeTruthy()
    draw({ status: "failed", message: "x", retry: () => {} }, content, "ja")
    expect(screen.getByRole("button", { name: "もう一度読み込む" })).toBeTruthy()
    draw({ status: "loading" }, content, "ja")
    expect(screen.getByText("デッキを読み込んでいます…")).toBeTruthy()
    expect(screen.getAllByRole("heading").map((h) => h.textContent)).toContain("デッキ")
  })

  it("a deck of one slide says one slide", () => {
    draw({ status: "ready", deck: toSnapshot(deckPayload({ slides: [{ slug: "a", built: true, preview: null }] })) })
    expect(screen.getByText("1 slide in the outline")).toBeTruthy()
  })
})
