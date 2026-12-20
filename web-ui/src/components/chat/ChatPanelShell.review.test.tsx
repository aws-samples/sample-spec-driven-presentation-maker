// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * The chat sheet beside the comment tool:
 * - Esc inside an open card closes the card only; Esc anywhere else still closes the sheet.
 * - Drawing the first frame opens the sheet, and the focus stays in the frame's card.
 */

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { forwardRef, useState } from "react"
import { act, fireEvent, screen } from "@testing-library/react"
import { renderWithIntl } from "@/test/renderWithIntl"

vi.mock("sonner", () => ({ toast: Object.assign(vi.fn(() => "toast-1"), { dismiss: vi.fn() }) }))
vi.mock("@/services/deckService", () => ({ createReview: vi.fn() }))
vi.mock("@/components/chat/ChatPanel", () => ({
  ChatPanel: forwardRef(function FakeChatPanel() { return <textarea aria-label="Chat message input" /> }),
}))
vi.mock("@/lib/mode", () => ({ IS_LOCAL: false }))
vi.mock("@/services/localService", () => ({ stopLocalAgent: vi.fn() }))

import { ChatPanelShell } from "./ChatPanelShell"
import { ReviewCommentCard, ReviewKeyboard, ReviewProvider, ReviewSlideLayer, useReview, type ReviewContextValue } from "@/deck-surface"

let api: ReviewContextValue
const editor = () => screen.queryByPlaceholderText(/Describe the change/)
const setApi = (value: ReviewContextValue | null) => { api = value as ReviewContextValue }
function Capture() {
  setApi(useReview())
  return null
}

const BOX = { left: 0, top: 0, right: 960, bottom: 540, width: 960, height: 540, x: 0, y: 0, toJSON: () => ({}) } as DOMRect

/**
 * A page in short: the review's `openChat` opens the sheet (the Styles page does this; the deck
 * page sends from the tray and does not open the chat, but its sheet has the same focus timer).
 */
function Deck({ onClose, initiallyOpen }: { onClose: () => void; initiallyOpen: boolean }) {
  const [open, setOpen] = useState(initiallyOpen)
  return (
    <ReviewProvider deckId="d1" slugs={["intro"]} enabled agentBusy={false} openChat={() => setOpen(true)} createRequest={vi.fn()}>
      <Capture />
      <div data-deck-surface="">
        <div data-slide-scroller="">
          <div data-review-slide="intro" className="relative">
            <ReviewSlideLayer slug="intro" index={0} />
          </div>
        </div>
      </div>
      <ReviewKeyboard />
      <ReviewCommentCard />
      <ChatPanelShell open={open} onClose={onClose} deckId="d1" />
    </ReviewProvider>
  )
}

function renderDeck(onClose: () => void, initiallyOpen = true) {
  renderWithIntl(<Deck onClose={onClose} initiallyOpen={initiallyOpen} />)
  act(() => { api.setToolOn(true) })
  const layer = document.querySelector<HTMLElement>("[data-review-layer]")!
  fireEvent.pointerDown(layer, { clientX: 100, clientY: 100, button: 0, pointerId: 1 })
  fireEvent.pointerMove(layer, { clientX: 300, clientY: 250, pointerId: 1 })
  fireEvent.pointerUp(layer, { clientX: 300, clientY: 250, button: 0, pointerId: 1 })
  expect(api.editor?.key).toBe("A")
}

describe("Esc with a comment card open beside the chat sheet", () => {
  beforeEach(() => {
    localStorage.clear()
    vi.spyOn(Element.prototype, "getBoundingClientRect").mockReturnValue(BOX)
  })
  afterEach(() => {
    vi.restoreAllMocks()
  })

  it("in the card's editor closes the card and keeps the sheet open", () => {
    const onClose = vi.fn()
    renderDeck(onClose)
    fireEvent.keyDown(editor()!, { key: "Escape" })
    expect(api.editor).toBeNull()
    expect(onClose).not.toHaveBeenCalled()
  })

  it("on the card's close button closes the card and keeps the sheet open", () => {
    const onClose = vi.fn()
    renderDeck(onClose)
    const close = screen.getByRole("button", { name: "Close (Esc)" })
    close.focus()
    fireEvent.keyDown(close, { key: "Escape" })
    expect(api.editor).toBeNull()
    expect(onClose).not.toHaveBeenCalled()
  })

  it("outside the card closes the sheet", () => {
    const onClose = vi.fn()
    renderDeck(onClose)
    act(() => { api.closeEditor(true) })
    fireEvent.keyDown(document.body, { key: "Escape" })
    expect(onClose).toHaveBeenCalledTimes(1)
  })
})

describe("Drawing the first frame with the chat sheet closed", () => {
  beforeEach(() => {
    localStorage.clear()
    vi.useFakeTimers()
    vi.spyOn(Element.prototype, "getBoundingClientRect").mockReturnValue(BOX)
  })
  afterEach(() => {
    vi.useRealTimers()
    vi.restoreAllMocks()
  })

  it("opens the sheet and keeps the focus in the card's editor", () => {
    renderDeck(() => {}, false)
    expect(document.activeElement).toBe(editor())
    expect(document.querySelector("aside")?.getAttribute("data-open")).toBe("true")
    act(() => { vi.advanceTimersByTime(1000) })
    expect(document.activeElement).toBe(editor())
  })
})

describe("The sheet's focus as it opens", () => {
  beforeEach(() => { vi.useFakeTimers() })
  afterEach(() => { vi.useRealTimers() })

  function Page() {
    const [open, setOpen] = useState(false)
    return (
      <>
        <button onClick={() => setOpen(true)}>Open chat</button>
        <button>Elsewhere</button>
        <ChatPanelShell open={open} onClose={() => setOpen(false)} deckId="d1" />
      </>
    )
  }

  it("goes to the chat input when nothing was pressed meanwhile", () => {
    renderWithIntl(<Page />)
    const opener = screen.getByRole("button", { name: "Open chat" })
    act(() => { opener.focus() })
    fireEvent.click(opener)
    act(() => { vi.advanceTimersByTime(1000) })
    // The sheet's own input (the shell draws the deck's chat and the home chat; one is shown).
    expect(document.activeElement).toBe(document.querySelector("aside textarea"))
  })

  it("stays on a button the reader focused while the sheet slid in", () => {
    renderWithIntl(<Page />)
    fireEvent.click(screen.getByRole("button", { name: "Open chat" }))
    const elsewhere = screen.getByRole("button", { name: "Elsewhere" })
    act(() => { elsewhere.focus() })
    act(() => { vi.advanceTimersByTime(1000) })
    expect(document.activeElement).toBe(elsewhere)
  })
})
