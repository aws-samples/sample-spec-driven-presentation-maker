// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * Where a dragged outline row lands, from the rows' boxes taken when the drag began and the
 * pointer's vertical position (both in the same coordinates: the list's content, so that
 * scrolling during the drag adds its offset to `y`).
 *
 * Above a row's midpoint is before that row. Each chapter's end (its "Add slide" row, which an
 * empty chapter has too) is a place of its own: anything below the last row's midpoint and
 * above the end's bottom lands there.
 */

import type { SlideDropTarget } from "./edits"

export type RowBox =
  | { kind: "slide"; id: string; sectionId: string; top: number; bottom: number }
  | { kind: "chapter-end"; sectionId: string; top: number; bottom: number }

/** Where the drop line is drawn. */
export type DropLine = { before: string } | { after: string } | { chapterEnd: string }

export interface Drop { target: SlideDropTarget; line: DropLine }

/** `boxes` in the order they are drawn; null when there is nothing to drop on. */
export function dropTarget(boxes: readonly RowBox[], y: number): Drop | null {
  for (const box of boxes) {
    if (box.kind === "slide") {
      if (y < (box.top + box.bottom) / 2) return { target: { kind: "slide", id: box.id }, line: { before: box.id } }
    } else if (y < box.bottom) {
      return { target: { kind: "chapter-end", sectionId: box.sectionId }, line: { chapterEnd: box.sectionId } }
    }
  }
  const last = boxes.at(-1)
  if (!last) return null
  const target: SlideDropTarget = { kind: "chapter-end", sectionId: last.sectionId }
  return { target, line: last.kind === "slide" ? { after: last.id } : { chapterEnd: last.sectionId } }
}

export const EDGE_PX = 48
export const EDGE_SCROLL_MAX = 12

/** How far to scroll the list this frame: up to 12 px, faster nearer the edge, within 48 px of the top (negative) or the bottom. */
export function edgeScroll(y: number, top: number, bottom: number): number {
  const speed = (depth: number) => Math.round(EDGE_SCROLL_MAX * Math.min(1, Math.max(0, depth) / EDGE_PX))
  if (y < top + EDGE_PX) return -speed(top + EDGE_PX - y) || 0
  if (y > bottom - EDGE_PX) return speed(y - (bottom - EDGE_PX))
  return 0
}
