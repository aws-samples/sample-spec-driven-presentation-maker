// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0

import { describe, expect, it } from "vitest"
import type { SlideStamp } from "@/deck-surface/ports"
import {
  FOLLOW_PAUSE_MS, afterDrawing, changedSlides, followAllowed, nextStageSlide, seedDrawn, shouldDraw, type FollowState,
} from "./followChange"

const deck = (stamps: Record<string, string | null>): SlideStamp[] =>
  Object.entries(stamps).map(([slug, stamp]) => ({ slug, built: null, stamp }))
const still: FollowState = { stage: "a", waiting: null, drawing: false, reducedMotion: false, canFollow: true }

describe("changedSlides", () => {
  it("lists changed and new previews in the outline's order, not a slide that lost its preview", () => {
    const prev = deck({ a: "1", b: "1", c: "1", d: null })
    expect(changedSlides(prev, deck({ c: "2", a: "2", b: "1", d: "1", e: "1", f: null }))).toEqual(["c", "a", "d", "e"])
    expect(changedSlides(prev, deck({ a: "1", b: null }))).toEqual([])
  })
})

describe("nextStageSlide", () => {
  const prev = deck({ a: "1", b: "1", c: "1", d: "1" })

  it("the first reading is no change", () => {
    expect(nextStageSlide(null, prev, still)).toEqual({ stage: "a", waiting: null })
  })

  it("3 slides change at once: the stage goes to the last of them in the outline's order", () => {
    const next = deck({ a: "1", b: "2", c: "2", d: "2" })
    expect(nextStageSlide(prev, next, still)).toEqual({ stage: "d", waiting: null })
    // The order is the outline's, not the order the changes were listed in.
    expect(nextStageSlide(prev, deck({ d: "2", b: "2", a: "1", c: "2" }), still)).toEqual({ stage: "c", waiting: null })
  })

  it("stays when it may not follow (another tab, the comment tool, an edit, a choice within 3 s)", () => {
    expect(nextStageSlide(prev, deck({ a: "1", b: "2", c: "1", d: "1" }), { ...still, canFollow: false })).toEqual({ stage: "a", waiting: null })
  })

  it("the slide on the stage changed: it stays, to be drawn again where it is", () => {
    expect(nextStageSlide(prev, deck({ a: "2", b: "1", c: "1", d: "1" }), still)).toEqual({ stage: "a", waiting: null })
  })

  it("a change during the drawing waits, the latest replaces it, and it goes on the stage when the drawing ends", () => {
    const drawing = { ...still, drawing: true }
    const first = nextStageSlide(prev, deck({ a: "1", b: "2", c: "1", d: "1" }), drawing)
    expect(first).toEqual({ stage: "a", waiting: "b" })
    const second = nextStageSlide(deck({ a: "1", b: "2", c: "1", d: "1" }), deck({ a: "1", b: "2", c: "2", d: "1" }), { ...drawing, ...first })
    expect(second).toEqual({ stage: "a", waiting: "c" })
    // A reading without a change keeps it waiting.
    expect(nextStageSlide(deck({ a: "1", b: "2", c: "2", d: "1" }), deck({ a: "1", b: "2", c: "2", d: "1" }), { ...drawing, ...second }))
      .toEqual({ stage: "a", waiting: "c" })
    expect(afterDrawing({ ...second, canFollow: true }, prev)).toEqual({ stage: "c", waiting: null })
  })

  it("a change during the drawing is dropped when the conditions fail at its end", () => {
    expect(afterDrawing({ stage: "a", waiting: "c", canFollow: false }, prev)).toEqual({ stage: "a", waiting: null })
    // Or the waiting slide left the deck.
    expect(afterDrawing({ stage: "a", waiting: "x", canFollow: true }, prev)).toEqual({ stage: "a", waiting: null })
  })

  it("with reduced motion there is no drawing to wait for", () => {
    const next = deck({ a: "1", b: "2", c: "1", d: "1" })
    expect(nextStageSlide(prev, next, { ...still, drawing: true, reducedMotion: true })).toEqual({ stage: "b", waiting: null })
  })
})

describe("followAllowed", () => {
  const base = { active: true, toolOn: false, editing: false, lastPick: 0, now: FOLLOW_PAUSE_MS }
  it("needs the Slides tab, the tool off, no edit, and 3 s since the reader chose", () => {
    expect(followAllowed(base)).toBe(true)
    expect(followAllowed({ ...base, active: false })).toBe(false)
    expect(followAllowed({ ...base, toolOn: true })).toBe(false)
    expect(followAllowed({ ...base, editing: true })).toBe(false)
    expect(followAllowed({ ...base, now: FOLLOW_PAUSE_MS - 1 })).toBe(false)
  })
})

describe("drawing on the stage", () => {
  const changed = [{ changed: false }, { changed: true }]
  it("slides that were there when the deck opened are not drawn", () => {
    const drawn = seedDrawn(deck({ a: "1", b: null }))
    expect(shouldDraw(drawn, "a", "1", changed, true)).toBe(false)
  })
  it("a rebuilt slide, or one made after the deck opened, with a changed part and the stage seen, is drawn", () => {
    const drawn = seedDrawn(deck({ a: "1", b: null }))
    expect(shouldDraw(drawn, "a", "2", changed, true)).toBe(true)
    expect(shouldDraw(drawn, "b", "1", changed, true)).toBe(true)
    expect(shouldDraw(drawn, "c", "1", changed, true)).toBe(true)
    expect(shouldDraw(drawn, "a", "2", [{ changed: false }], true)).toBe(false)
    expect(shouldDraw(drawn, "a", "2", changed, false)).toBe(false)
  })
})
