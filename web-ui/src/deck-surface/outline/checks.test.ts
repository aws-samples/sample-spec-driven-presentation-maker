// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0

import { describe, expect, it } from "vitest"
import { parseOutlineDocument, type SlideNode } from "./outlineDocument"
import { OUTLINE_SLUG_RE, slideProblems, slugProblems } from "./checks"

const problemsBySlug = (text: string) => {
  const doc = parseOutlineDocument(text)
  const found = slideProblems(doc)
  return Object.fromEntries(doc.nodes.filter((node): node is SlideNode => node.type === "slide").map((slide) => [slide.slug, found.get(slide.id) ?? []]))
}

describe("the outline's checks", () => {
  it("a slug is lowercase letters, digits and hyphens", () => {
    expect(["intro", "q3-sales", "2026"].every((slug) => OUTLINE_SLUG_RE.test(slug))).toBe(true)
    expect(["Bad Slug", "a_b", "日本", ""].some((slug) => OUTLINE_SLUG_RE.test(slug))).toBe(false)
    expect(slugProblems("Bad Slug", 1)).toEqual([{ kind: "slugShape" }])
    expect(slugProblems("defs", 1)).toEqual([{ kind: "slugReserved" }])
    expect(slugProblems("intro", 2)).toEqual([{ kind: "slugTwice" }])
    expect(slugProblems("intro", 1)).toEqual([])
  })

  it("mark each slide's slug, claim and fields", () => {
    expect(problemsBySlug([
      "- [good] A claim",
      "  - body: Text",
      "- [thumbnail] Reserved",
      "- [Bad Slug] Odd",
      "- [twice] One",
      "- [twice] Two",
      "- [quiet]",
      "  - body:",
      "  - visual: ",
      "  - body: filled",
    ].join("\n"))).toEqual({
      good: [],
      thumbnail: [{ kind: "slugReserved" }],
      "Bad Slug": [{ kind: "slugShape" }],
      twice: [{ kind: "slugTwice" }],
      quiet: [{ kind: "saysNothing" }, { kind: "subItemEmpty", key: "body" }, { kind: "subItemEmpty", key: "visual" }],
    })
  })

  it("mark a `- key:` line under a slide that is read as text", () => {
    const text = ["- [a] Claim", "  - notes: x", "", "  - Body: y", "Plain prose", "  - later: z", "- [b] Fine"].join("\n")
    expect(problemsBySlug(text)).toEqual({
      a: [{ kind: "readAsProse", key: "notes" }, { kind: "readAsProse", key: "Body" }],
      b: [],
    })
  })

  it("a slide without problems is not in the map", () => {
    expect(slideProblems(parseOutlineDocument("- [a] Claim\n")).size).toBe(0)
  })
})
