// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * outlineParser tests — discriminated union parsing and backward compatibility.
 */

import { describe, it, expect } from "vitest"
import { parseOutline } from "./outlineParser"
import type { OutlineEntry, SlideEntry, SectionEntry, ProseEntry } from "./outlineParser"

describe("outlineParser", () => {
  describe("parseOutline — discriminated union", () => {
    it("parses slide entries with type=slide", () => {
      const md = "- [intro] Welcome slide\n- [data] Key metrics"
      const entries = parseOutline(md)
      expect(entries).toHaveLength(2)
      expect(entries[0]).toEqual({
        type: "slide",
        slug: "intro",
        message: "Welcome slide",
        subItems: [],
      })
      expect(entries[1]).toEqual({
        type: "slide",
        slug: "data",
        message: "Key metrics",
        subItems: [],
      })
    })

    it("parses section headings with type=section", () => {
      const md = "## Introduction\n\n- [intro] Hello"
      const entries = parseOutline(md)
      expect(entries).toHaveLength(2)
      expect(entries[0]).toEqual({ type: "section", title: "Introduction" })
      expect(entries[1].type).toBe("slide")
    })

    it("preserves prose lines with type=prose", () => {
      const md = "This is introductory text\n\n- [slide-1] First slide"
      const entries = parseOutline(md)
      expect(entries).toHaveLength(2)
      expect(entries[0]).toEqual({ type: "prose", text: "This is introductory text" })
      expect(entries[1].type).toBe("slide")
    })

    it("preserves document order across all entry types", () => {
      const md = [
        "# Deck Title",
        "",
        "## Part One",
        "Some context about this section.",
        "",
        "- [slide-1] First slide",
        "  - body: Hello world",
        "",
        "## Part Two",
        "",
        "- [slide-2] Second slide",
        "More trailing text",
      ].join("\n")
      const entries = parseOutline(md)
      const types = entries.map((e) => e.type)
      // # heading is prose (only ## is section), "Some context" is prose,
      // then section, slide, section, slide, prose
      expect(types).toEqual(["prose", "section", "prose", "slide", "section", "slide", "prose"])
    })

    it("does not silently discard any non-blank content", () => {
      const md = [
        "Preamble line",
        "## Section A",
        "- [a1] Slide A1",
        "Random text between slides",
        "- [a2] Slide A2",
        "## Section B",
        "- [b1] Slide B1",
        "Epilogue",
      ].join("\n")
      const entries = parseOutline(md)
      // Every non-blank line should be present
      expect(entries).toHaveLength(8)
      expect(entries.map((e) => e.type)).toEqual([
        "prose", "section", "slide", "prose", "slide", "section", "slide", "prose",
      ])
    })

    it("blank lines are not represented in output", () => {
      const md = "\n\n- [s1] Slide\n\n\n- [s2] Slide\n\n"
      const entries = parseOutline(md)
      expect(entries).toHaveLength(2)
      expect(entries.every((e) => e.type === "slide")).toBe(true)
    })

    it("attaches sub-items to the preceding slide entry", () => {
      const md = [
        "- [slide-1] My Slide",
        "  - body: This is what I say",
        "  - visual: Bar chart",
        "  - evidence: Data shows X",
      ].join("\n")
      const entries = parseOutline(md)
      expect(entries).toHaveLength(1)
      const slide = entries[0] as SlideEntry
      expect(slide.subItems).toHaveLength(3)
      expect(slide.subItems[0]).toEqual({ key: "body", value: "This is what I say" })
      expect(slide.subItems[1]).toEqual({ key: "visual", value: "Bar chart" })
      expect(slide.subItems[2]).toEqual({ key: "evidence", value: "Data shows X" })
    })

    it("sub-items without a preceding slide become prose", () => {
      const md = "  - body: orphan sub-item"
      const entries = parseOutline(md)
      // The sub-item regex won't match without a current slide, treated as prose
      expect(entries).toHaveLength(1)
      expect(entries[0].type).toBe("prose")
    })

    it("preserves legacy sub-item keys as prose", () => {
      const entries = parseOutline("- [s1] Slide\n  - what_to_say: Legacy detail")
      expect((entries[0] as SlideEntry).subItems).toHaveLength(0)
      expect(entries[1]).toEqual({ type: "prose", text: "  - what_to_say: Legacy detail" })
    })

    it("section heading breaks sub-item attachment context", () => {
      const md = [
        "- [s1] Slide",
        "## New Section",
        "  - body: This should not attach to s1",
      ].join("\n")
      const entries = parseOutline(md)
      expect(entries).toHaveLength(3)
      const slide = entries[0] as SlideEntry
      expect(slide.subItems).toHaveLength(0)
      expect(entries[2].type).toBe("prose") // orphan sub-item becomes prose
    })

    it("handles legacy [N: Name] slug format", () => {
      const md = "- [1: Introduction] Welcome to the deck"
      const entries = parseOutline(md)
      expect(entries).toHaveLength(1)
      const slide = entries[0] as SlideEntry
      expect(slide.slug).toBe("1: Introduction")
      expect(slide.message).toBe("Welcome to the deck")
    })

    it("handles empty message in slide entries", () => {
      const md = "- [my-slug]"
      const entries = parseOutline(md)
      expect(entries).toHaveLength(1)
      const slide = entries[0] as SlideEntry
      expect(slide.slug).toBe("my-slug")
      expect(slide.message).toBe("")
    })

    it("recognizes only ## as section headings (not # or ###)", () => {
      const md = "# H1 Title\n## H2 Section\n### H3 Subsection"
      const entries = parseOutline(md)
      const sections = entries.filter((e) => e.type === "section")
      expect(sections).toHaveLength(1)
      expect((sections[0] as SectionEntry).title).toBe("H2 Section")
      // # and ### become prose
      const proseEntries = entries.filter((e) => e.type === "prose")
      expect(proseEntries).toHaveLength(2)
    })

    it("handles unrecognized content gracefully as prose", () => {
      const md = [
        "---",
        "metadata: value",
        "> blockquote",
        "1. numbered list",
        "* unordered list",
        "```code```",
      ].join("\n")
      const entries = parseOutline(md)
      // All should become prose (none are slides or ## sections)
      expect(entries.every((e) => e.type === "prose")).toBe(true)
      expect(entries).toHaveLength(6)
    })
  })

  describe("the outline's opening rationale", () => {
    // workflows/orchestrator.md requires the rationale between the deck title and the
    // first `##`, as prose. These two cases are why: the storyboard groups entries by
    // section and numbers each group that has one, so a `##` here is a chapter with no
    // slides in it, and every chapter after it is numbered one higher.
    const rationale = "Conclusion-first: the audience approves budgets, so the ask leads.\nA narrative arc was the alternative."

    it("renders as prose, with no section before the first chapter, when written as the guide says", () => {
      const md = `# Deck\n\n${rationale}\n\n## Intro\n- [intro] Why this matters`
      const entries = parseOutline(md)
      const firstSection = entries.findIndex((e) => e.type === "section")
      expect((entries[firstSection] as SectionEntry).title).toBe("Intro")
      // Everything before the first chapter is prose: the title line and the rationale.
      expect(entries.slice(0, firstSection).every((e) => e.type === "prose")).toBe(true)
      expect(entries.filter((e) => e.type === "section")).toHaveLength(1)
    })

    it("becomes a chapter of its own under a ## heading, which is what the guide forbids", () => {
      const md = `# Deck\n\n## Why this structure\n\n${rationale}\n\n## Intro\n- [intro] Why this matters`
      const entries = parseOutline(md)
      const sections = entries.filter((e): e is SectionEntry => e.type === "section")
      expect(sections.map((s) => s.title)).toEqual(["Why this structure", "Intro"])
      // No slide belongs to the first one: the storyboard draws it as an empty chapter 01.
      const firstSectionAt = entries.findIndex((e) => e.type === "section")
      const beforeNextSection = entries.slice(firstSectionAt + 1, entries.findIndex((e, i) => i > firstSectionAt && e.type === "section"))
      expect(beforeNextSection.some((e) => e.type === "slide")).toBe(false)
    })
  })

  describe("backward compatibility — old OutlineSlide[] consumers", () => {
    it("slide entries have all fields expected by legacy consumers", () => {
      const md = "- [intro] Welcome\n  - body: Hello\n  - evidence: Data"
      const entries = parseOutline(md)
      const slide = entries.find((e): e is SlideEntry => e.type === "slide")!
      // Legacy interface fields
      expect(slide).toHaveProperty("slug")
      expect(slide).toHaveProperty("message")
      expect(slide).toHaveProperty("subItems")
      expect(slide.subItems[0]).toHaveProperty("key")
      expect(slide.subItems[0]).toHaveProperty("value")
    })
  })
})
