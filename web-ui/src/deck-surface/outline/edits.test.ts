// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0

import { describe, expect, it } from "vitest"
import { newSection, newSlide, parseOutlineDocument, serializeOutline, type OutlineDocument, type SectionNode, type SlideNode } from "./outlineDocument"
import {
  appendSection, deleteSection, deleteSlide, insertAfter, insertAtChapterEnd, moveSlideInDocument, nudgeSlide, setPreamble, setSlideSlug, slideCopy,
} from "./edits"
import { chapterGroups } from "./chapters"

const BASE = [
  "# Deck",
  "",
  "## Opening",
  "",
  "- [one] First claim",
  "  - body: First body",
  "",
  "- [two] Second claim",
  "  - visual: Chart",
  "",
  "## Decision",
  "",
  "- [three] Third claim",
  "",
  "## Empty",
  "",
].join("\n")

const slides = (doc: OutlineDocument) => doc.nodes.filter((node): node is SlideNode => node.type === "slide")
const sections = (doc: OutlineDocument) => doc.nodes.filter((node): node is SectionNode => node.type === "section")
const bySlug = (doc: OutlineDocument, slug: string) => slides(doc).find((slide) => slide.slug === slug)!
/** Each chapter's title and its slides' slugs. */
const layout = (doc: OutlineDocument) => chapterGroups(doc).map((group) => [
  group.section?.title ?? "", group.nodes.filter((node): node is SlideNode => node.type === "slide").map((slide) => slide.slug),
])

describe("nudging a slide", () => {
  it("changes places with its neighbour inside a chapter", () => {
    const doc = parseOutlineDocument(BASE)
    const next = nudgeSlide(doc, bySlug(doc, "one").id, 1)
    expect(layout(next)).toEqual([["Opening", ["two", "one"]], ["Decision", ["three"]], ["Empty", []]])
    // The lines between them stay where they were.
    expect(serializeOutline(next)).toBe(BASE.replace("- [one] First claim\n  - body: First body", "@").replace("- [two] Second claim\n  - visual: Chart", "- [one] First claim\n  - body: First body").replace("@", "- [two] Second claim\n  - visual: Chart"))
  })

  it("crosses into the next chapter as its first slide, and back as the previous chapter's last", () => {
    const doc = parseOutlineDocument(BASE)
    const two = bySlug(doc, "two").id
    const down = nudgeSlide(doc, two, 1)
    expect(layout(down)).toEqual([["Opening", ["one"]], ["Decision", ["two", "three"]], ["Empty", []]])
    const back = nudgeSlide(down, two, -1)
    expect(layout(back)).toEqual([["Opening", ["one", "two"]], ["Decision", ["three"]], ["Empty", []]])
    // The blank line after it goes with it: one blank line between slides, and back gives the same text.
    expect(serializeOutline(down)).toBe(BASE.replace("- [two] Second claim\n  - visual: Chart\n\n", "").replace("## Decision\n\n", "## Decision\n\n- [two] Second claim\n  - visual: Chart\n\n"))
    expect(serializeOutline(back)).toBe(BASE)
  })

  it("into an empty chapter and back gives the same text", () => {
    const doc = parseOutlineDocument(BASE)
    const three = bySlug(doc, "three").id
    const down = nudgeSlide(doc, three, 1)
    expect(serializeOutline(down)).toBe(BASE.replace("- [three] Third claim\n\n", "") + "\n- [three] Third claim\n")
    expect(serializeOutline(nudgeSlide(down, three, -1))).toBe(BASE)
  })

  it("goes into an empty chapter, and stops at the first and the last place", () => {
    const doc = parseOutlineDocument(BASE)
    const three = bySlug(doc, "three").id
    const down = nudgeSlide(doc, three, 1)
    expect(layout(down)).toEqual([["Opening", ["one", "two"]], ["Decision", []], ["Empty", ["three"]]])
    expect(nudgeSlide(down, three, 1)).toBe(down)
    expect(nudgeSlide(doc, bySlug(doc, "one").id, -1)).toBe(doc)
  })

  it("goes before the first chapter only when slides are already there", () => {
    const doc = parseOutlineDocument("- [lead] Lead\n\n## A\n\n- [a] A\n")
    const a = bySlug(doc, "a").id
    expect(layout(nudgeSlide(doc, a, -1))).toEqual([["", ["lead", "a"]], ["A", []]])
  })
})

describe("moving a slide by dropping it", () => {
  it("lands before a slide in another chapter", () => {
    const doc = parseOutlineDocument(BASE)
    const next = moveSlideInDocument(doc, bySlug(doc, "one").id, { kind: "slide", id: bySlug(doc, "three").id })
    expect(layout(next)).toEqual([["Opening", ["two"]], ["Decision", ["one", "three"]], ["Empty", []]])
  })

  it("lands at a chapter's end and in an empty chapter", () => {
    const doc = parseOutlineDocument(BASE)
    const [opening, , empty] = sections(doc)
    const one = bySlug(doc, "one").id
    expect(layout(moveSlideInDocument(doc, one, { kind: "chapter-end", sectionId: opening.id }))).toEqual([["Opening", ["two", "one"]], ["Decision", ["three"]], ["Empty", []]])
    expect(layout(moveSlideInDocument(doc, one, { kind: "chapter-end", sectionId: empty.id }))).toEqual([["Opening", ["two"]], ["Decision", ["three"]], ["Empty", ["one"]]])
  })

  it("onto itself or nowhere returns the same document", () => {
    const doc = parseOutlineDocument(BASE)
    const one = bySlug(doc, "one").id
    expect(moveSlideInDocument(doc, one, { kind: "slide", id: one })).toBe(doc)
    expect(moveSlideInDocument(doc, one, { kind: "chapter-end", sectionId: "gone" })).toBe(doc)
  })
})

describe("adding, duplicating and deleting", () => {
  it("adds a slide at a chapter's end with a blank line in the file's line end", () => {
    const doc = parseOutlineDocument(BASE.replace(/\n/g, "\r\n"))
    const [opening] = sections(doc)
    const next = insertAtChapterEnd(doc, opening.id, { ...newSlide("slide-4"), message: "New" })
    expect(serializeOutline(next)).toContain("- [two] Second claim\r\n  - visual: Chart\r\n- [slide-4] New\r\n\r\n\r\n## Decision")
  })

  it("a copy has a new id and slug, and its lines are written anew", () => {
    const doc = parseOutlineDocument(BASE)
    const one = bySlug(doc, "one")
    const copy = slideCopy(doc, one)
    expect(copy.id).not.toBe(one.id)
    expect(copy.slug).toBe("one-copy")
    expect(copy.raw).toBeUndefined()
    expect(copy.subItems.every((item) => item.raw === undefined)).toBe(true)
    const next = insertAfter(doc, one.id, copy)
    expect(slides(next).map((slide) => slide.slug)).toEqual(["one", "one-copy", "two", "three"])
  })

  it("deletes a slide, and a chapter whose slides stay in the chapter before", () => {
    const doc = parseOutlineDocument(BASE)
    expect(slides(deleteSlide(doc, bySlug(doc, "two").id)).map((slide) => slide.slug)).toEqual(["one", "three"])
    const decision = sections(doc)[1]
    expect(layout(deleteSection(doc, decision.id))).toEqual([["Opening", ["one", "two", "three"]], ["Empty", []]])
    expect(deleteSlide(doc, decision.id)).toBe(doc)
    expect(deleteSection(doc, bySlug(doc, "one").id)).toBe(doc)
  })

  it("adds a chapter at the end, set off by blank lines", () => {
    const doc = parseOutlineDocument("- [a] A")
    const next = appendSection(doc, { ...newSection(), title: "New" })
    expect(serializeOutline(next)).toBe("- [a] A\n\n## New\n")
  })
})

describe("the slug", () => {
  it("is written anew when it changes, and the same slide comes back when it does not", () => {
    const doc = parseOutlineDocument("- [one] First claim\n")
    const one = slides(doc)[0]
    expect(setSlideSlug(one, " one ")).toBe(one)
    const renamed = setSlideSlug(one, "intro")
    expect(renamed.raw).toBeUndefined()
    expect(serializeOutline({ ...doc, nodes: [renamed] })).toBe("- [intro] First claim\n")
  })
})

describe("the preamble", () => {
  const WITH = "# Deck\n\nWhy this deck.\nFor whom.\n\n## A\n\n- [a] A\n"

  it("replaces the preamble's lines and keeps the blank lines around it", () => {
    const doc = parseOutlineDocument(WITH)
    expect(serializeOutline(setPreamble(doc, "One line only."))).toBe("# Deck\n\nOne line only.\n\n## A\n\n- [a] A\n")
  })

  it("the same text returns the same document", () => {
    const doc = parseOutlineDocument(WITH)
    expect(setPreamble(doc, "Why this deck.\nFor whom.")).toBe(doc)
    expect(setPreamble(doc, "\nWhy this deck.\nFor whom.\n\n")).toBe(doc)
  })

  it("a first preamble goes under the title, set off by blank lines", () => {
    expect(serializeOutline(setPreamble(parseOutlineDocument("# Deck\n## A\n"), "Intro"))).toBe("# Deck\n\nIntro\n\n## A\n")
    expect(serializeOutline(setPreamble(parseOutlineDocument("# Deck\n\n## A\n"), "Intro"))).toBe("# Deck\n\nIntro\n\n## A\n")
  })

  it("an emptied preamble leaves one blank line", () => {
    expect(serializeOutline(setPreamble(parseOutlineDocument(WITH), "  "))).toBe("# Deck\n\n## A\n\n- [a] A\n")
  })

  it("keeps the file's CRLF line ends", () => {
    const crlf = WITH.replace(/\n/g, "\r\n")
    expect(serializeOutline(setPreamble(parseOutlineDocument(crlf), "New."))).toBe("# Deck\r\n\r\nNew.\r\n\r\n## A\r\n\r\n- [a] A\r\n")
  })
})
