// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0

import { describe, expect, it } from "vitest"
import { placeCard, type Box } from "./placement"

const card = { width: 300, height: 100 }
const wide: Box = { left: 0, top: 0, right: 1200, bottom: 700 }
const narrow: Box = { left: 0, top: 0, right: 360, bottom: 560 }
const overlaps = (a: Box, b: Box) => a.left < b.right && b.left < a.right && a.top < b.bottom && b.top < a.bottom
const boxOf = (p: { left: number; top: number }): Box => ({ left: p.left, top: p.top, right: p.left + card.width, bottom: p.top + card.height })

describe("placeCard", () => {
  it("goes right of the frame, its top on the frame's tag", () => {
    expect(placeCard({ left: 100, top: 200, right: 300, bottom: 320 }, card, wide)).toEqual({ left: 312, top: 180, side: "right" })
  })

  it("goes left when the right has no room", () => {
    expect(placeCard({ left: 800, top: 200, right: 1000, bottom: 320 }, card, wide)).toEqual({ left: 488, top: 180, side: "left" })
  })

  it("keeps inside the bounds from top to bottom", () => {
    expect(placeCard({ left: 100, top: 5, right: 300, bottom: 60 }, card, wide).top).toBe(8)
    expect(placeCard({ left: 100, top: 680, right: 300, bottom: 695 }, card, wide).top).toBe(592)
  })

  it("goes below a frame in a column with no room beside it, clear of the frame", () => {
    for (const left of [29, 140, 247]) {
      const frame = { left, top: 149, right: left + 84, bottom: 205 }
      const at = placeCard(frame, card, narrow)
      expect(at.side).toBe("below")
      expect(at.top).toBe(217)
      expect(overlaps(boxOf(at), frame)).toBe(false)
      expect(at.left).toBeGreaterThanOrEqual(8)
      expect(at.left + card.width).toBeLessThanOrEqual(352)
    }
  })

  it("goes above when below has no room either", () => {
    const frame = { left: 140, top: 400, right: 224, bottom: 540 }
    const at = placeCard(frame, card, narrow)
    expect(at).toEqual({ left: 52, top: 268, side: "above" })
    expect(overlaps(boxOf(at), frame)).toBe(false)
  })

  it("says so when no side has room", () => {
    const frame = { left: 20, top: 20, right: 340, bottom: 540 }
    expect(placeCard(frame, card, narrow).side).toBe("over")
  })
})
