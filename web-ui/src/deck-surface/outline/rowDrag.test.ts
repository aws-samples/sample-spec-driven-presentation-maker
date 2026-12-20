// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0

import { describe, expect, it } from "vitest"
import { dropTarget, edgeScroll, type RowBox } from "./rowDrag"

// Chapter A: rows a1 (0–40) and a2 (40–80), its end (80–110); chapter B is empty: its end (150–180).
const BOXES: RowBox[] = [
  { kind: "slide", id: "a1", sectionId: "A", top: 0, bottom: 40 },
  { kind: "slide", id: "a2", sectionId: "A", top: 40, bottom: 80 },
  { kind: "chapter-end", sectionId: "A", top: 80, bottom: 110 },
  { kind: "chapter-end", sectionId: "B", top: 150, bottom: 180 },
]

describe("where a dragged row lands", () => {
  it("above a row's midpoint is before that row", () => {
    expect(dropTarget(BOXES, 5)).toEqual({ target: { kind: "slide", id: "a1" }, line: { before: "a1" } })
    expect(dropTarget(BOXES, 19)).toEqual({ target: { kind: "slide", id: "a1" }, line: { before: "a1" } })
    expect(dropTarget(BOXES, 21)).toEqual({ target: { kind: "slide", id: "a2" }, line: { before: "a2" } })
  })

  it("below the last row's midpoint is the chapter's end", () => {
    expect(dropTarget(BOXES, 61)).toEqual({ target: { kind: "chapter-end", sectionId: "A" }, line: { chapterEnd: "A" } })
    expect(dropTarget(BOXES, 109)).toEqual({ target: { kind: "chapter-end", sectionId: "A" }, line: { chapterEnd: "A" } })
  })

  it("an empty chapter is a place too, and below everything is the last chapter's end", () => {
    expect(dropTarget(BOXES, 130)).toEqual({ target: { kind: "chapter-end", sectionId: "B" }, line: { chapterEnd: "B" } })
    expect(dropTarget(BOXES, 500)).toEqual({ target: { kind: "chapter-end", sectionId: "B" }, line: { chapterEnd: "B" } })
  })

  it("below a last row without a chapter end is after that row", () => {
    expect(dropTarget(BOXES.slice(0, 2), 70)).toEqual({ target: { kind: "chapter-end", sectionId: "A" }, line: { after: "a2" } })
  })

  it("nowhere without rows", () => {
    expect(dropTarget([], 10)).toBeNull()
  })
})

describe("scrolling near the list's edges", () => {
  it("is up to 12 px a frame within 48 px of an edge, faster nearer it", () => {
    expect(edgeScroll(300, 0, 600)).toBe(0)
    expect(edgeScroll(48, 0, 600)).toBe(0)
    expect(edgeScroll(24, 0, 600)).toBe(-6)
    expect(edgeScroll(0, 0, 600)).toBe(-12)
    expect(edgeScroll(-40, 0, 600)).toBe(-12)
    expect(edgeScroll(552, 0, 600)).toBe(0)
    expect(edgeScroll(576, 0, 600)).toBe(6)
    expect(edgeScroll(700, 0, 600)).toBe(12)
  })
})
