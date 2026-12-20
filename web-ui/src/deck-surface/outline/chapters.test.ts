// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0

import { describe, expect, it } from "vitest"
import { parseOutlineDocument, type SlideNode } from "./outlineDocument"
import { CHAPTER_CLASSES, chapterColour, chapterGroups, preamble, slideChapters } from "./chapters"

const OUTLINE = [
  "# Deck",
  "",
  "Why this deck.",
  "For whom.",
  "",
  "- [lead] Before any chapter",
  "",
  "## Opening",
  "",
  "- [one] First",
  "A note in the chapter",
  "",
  "## Empty",
  "",
  "## Close",
  "- [two] Second",
  "",
].join("\n")

describe("the outline's chapters", () => {
  it("are a group of no chapter, then one per chapter; the title and preamble are not in them", () => {
    const groups = chapterGroups(parseOutlineDocument(OUTLINE))
    expect(groups.map((group) => [group.section?.title ?? null, group.nodes.filter((node) => node.type !== "prose" || node.text !== "")
      .map((node) => (node.type === "slide" ? (node as SlideNode).slug : node.type === "prose" ? node.text : ""))]))
      .toEqual([[null, ["lead"]], ["Opening", ["one", "A note in the chapter"]], ["Empty", []], ["Close", ["two"]]])
    expect(groups[0].id).toBe("root")
  })

  it("leave out the group of no chapter when nothing is in it", () => {
    const groups = chapterGroups(parseOutlineDocument("# Deck\n\nIntro\n\n## A\n- [a] A\n"))
    expect(groups.map((group) => group.section?.title)).toEqual(["A"])
  })

  it("the preamble is the text under the title before the first slide or chapter", () => {
    expect(preamble(parseOutlineDocument(OUTLINE))).toBe("Why this deck.\nFor whom.")
    expect(preamble(parseOutlineDocument("Intro without a title\n\n## A\n"))).toBe("Intro without a title")
    expect(preamble(parseOutlineDocument("# Deck\n\n## A\n"))).toBe("")
    expect(preamble(parseOutlineDocument("# Deck\r\n\r\nLine one\r\nLine two\r\n\r\n## A\r\n"))).toBe("Line one\nLine two")
  })

  it("take six colours in turn", () => {
    expect([1, 2, 3, 4, 5, 6, 7, 8, 12, 13].map(chapterColour)).toEqual([1, 2, 3, 4, 5, 6, 1, 2, 6, 1])
    expect(CHAPTER_CLASSES[1]).toEqual({ band: "bg-chapter-1", text: "text-chapter-1" })
    expect(CHAPTER_CLASSES[6]).toEqual({ band: "bg-chapter-6", text: "text-chapter-6" })
  })

  it("give each slide its chapter's position; slides before the first chapter have none", () => {
    expect([...slideChapters(OUTLINE)]).toEqual([["one", 1], ["two", 3]])
    expect(slideChapters(null).size).toBe(0)
    expect(slideChapters("").size).toBe(0)
  })
})
