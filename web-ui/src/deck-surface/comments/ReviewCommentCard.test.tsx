// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * Where the comment card goes: beside its frame (right, else left), else below, else above,
 * within the surface's root from side to side and the slide scroller from top to bottom; and
 * at that place on screen whatever ancestor moves the origin of its fixed box (a transform,
 * a container), which the anchor beside it measures.
 *
 * jsdom lays nothing out: the boxes are given. That a clipping ancestor does not cut the card
 * off is seen in a browser (e2e/comments.spec.ts).
 */

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { act } from "@testing-library/react"
import { renderWithIntl } from "@/test/renderWithIntl"
import { ReviewProvider, useReview, type ReviewContextValue } from "./ReviewProvider"
import { ReviewCommentCard } from "./ReviewCommentCard"

let api: ReviewContextValue
const setApi = (value: ReviewContextValue | null) => { api = value as ReviewContextValue }
function Capture() {
  setApi(useReview())
  return null
}

type Box = { left: number; top: number; right: number; bottom: number }
const ROOT: Box = { left: 100, top: 0, right: 900, bottom: 700 }
const SCROLLER: Box = { left: 100, top: 0, right: 900, bottom: 600 }
let frame: Box
let origin: Box

function rect({ left, top, right, bottom }: Box): DOMRect {
  return { left, top, right, bottom, x: left, y: top, width: right - left, height: bottom - top, toJSON: () => ({}) } as DOMRect
}

/** The card for frame A, opened, inside `wrapper` (an ancestor of the card alone). */
function openCard(wrapper: React.CSSProperties = {}) {
  renderWithIntl(
    <ReviewProvider deckId="d1" slugs={["intro"]} enabled agentBusy={false} createRequest={vi.fn()}>
      <Capture />
      <div data-deck-surface="">
        <div data-slide-scroller="">
          <div data-review-frame="A" />
        </div>
        <div data-testid="wrapper" style={wrapper}>
          <ReviewCommentCard />
        </div>
      </div>
    </ReviewProvider>,
  )
  act(() => { api.addFrame("intro", [10, 10, 200, 100]) })
  return document.querySelector<HTMLElement>("[data-review-card]")!
}

describe("ReviewCommentCard's place", () => {
  beforeEach(() => {
    origin = { left: 0, top: 0, right: 0, bottom: 0 }
    vi.spyOn(Element.prototype, "getBoundingClientRect").mockImplementation(function (this: Element) {
      if (this.hasAttribute("data-review-frame")) return rect(frame)
      if (this.hasAttribute("data-slide-scroller")) return rect(SCROLLER)
      if (this.hasAttribute("data-deck-surface")) return rect(ROOT)
      if (this.classList.contains("review-card-origin")) return rect(origin)
      return rect({ left: 0, top: 0, right: 0, bottom: 0 })
    })
  })
  afterEach(() => { vi.restoreAllMocks() })

  it("right of the frame, its top on the frame's tag", () => {
    frame = { left: 200, top: 100, right: 300, bottom: 200 }
    const card = openCard()
    expect(card.dataset.side).toBe("right")
    expect(card.style.left).toBe("312px")
    expect(card.style.top).toBe("80px")
  })

  it("left when the root has no room on the right (the root, not the window, is the limit)", () => {
    // The window (1024 px) would have room on the right; the root ends at 900.
    frame = { left: 500, top: 100, right: 650, bottom: 200 }
    const card = openCard()
    expect(card.dataset.side).toBe("left")
    expect(card.style.left).toBe("188px")
  })

  it("below when neither side has room, its left edge on the frame's", () => {
    frame = { left: 150, top: 100, right: 850, bottom: 200 }
    const card = openCard()
    expect(card.dataset.side).toBe("below")
    expect(card.style.left).toBe("150px")
    expect(card.style.top).toBe("212px")
  })

  it("above when there is no room below either", () => {
    frame = { left: 150, top: 300, right: 850, bottom: 595 }
    const card = openCard()
    expect(card.dataset.side).toBe("above")
    expect(card.style.top).toBe("268px")
  })

  it("lands at that place on screen when an ancestor that clips and transforms moves its origin", () => {
    frame = { left: 200, top: 100, right: 300, bottom: 200 }
    // The fixed card's (0, 0) is where the anchor beside it is: here 40, 30 off the window's corner.
    origin = { left: 40, top: 30, right: 40, bottom: 30 }
    const card = openCard({ overflow: "hidden", transform: "translate(40px, 30px)" })
    expect(card.dataset.side).toBe("right")
    expect(card.style.left).toBe(`${312 - 40}px`)
    expect(card.style.top).toBe(`${80 - 30}px`)
    // The anchor is the card's sibling: both share the ancestor that moves the origin.
    expect(card.previousElementSibling?.classList.contains("review-card-origin")).toBe(true)
  })
})
