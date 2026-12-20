// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * Where the comment card goes for a frame: right of it, else left, else below, else above.
 * Beside the frame the card's top is on the frame's tag; below or above, its left edge is on
 * the frame's. It stays inside `bounds` by `CARD_EDGE`. When no side has room it goes where it
 * went before this rule existed (left of the frame, over it if need be), and says so.
 */

export interface Box { left: number; top: number; right: number; bottom: number }
export interface CardSize { width: number; height: number }
export type CardSide = "right" | "left" | "below" | "above" | "over"
export interface CardPlace { left: number; top: number; side: CardSide }

/** Space between the frame and the card. */
export const CARD_GAP = 12
/** Space kept between the card and the edge of `bounds`. */
export const CARD_EDGE = 8
/** Height of the frame's tag, which sits above the frame's top edge. */
export const TAG_HEIGHT = 20

export function placeCard(frame: Box, card: CardSize, bounds: Box): CardPlace {
  const clamp = (v: number, min: number, max: number) => Math.max(min, Math.min(v, max))
  const minLeft = bounds.left + CARD_EDGE
  const maxLeft = bounds.right - CARD_EDGE - card.width
  const minTop = bounds.top + CARD_EDGE
  const maxTop = bounds.bottom - CARD_EDGE - card.height
  const besideTop = clamp(frame.top - TAG_HEIGHT, minTop, maxTop)
  const alignedLeft = clamp(frame.left, minLeft, maxLeft)

  const right = frame.right + CARD_GAP
  if (right <= maxLeft) return { left: right, top: besideTop, side: "right" }
  const left = frame.left - CARD_GAP - card.width
  if (left >= minLeft) return { left, top: besideTop, side: "left" }
  const below = frame.bottom + CARD_GAP
  if (below <= maxTop) return { left: alignedLeft, top: below, side: "below" }
  const above = frame.top - TAG_HEIGHT - CARD_GAP - card.height
  if (above >= minTop) return { left: alignedLeft, top: above, side: "above" }
  return { left: Math.max(minLeft, left), top: besideTop, side: "over" }
}
