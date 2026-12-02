// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * The web UI's frontmatter check, against the shared table the engine is also run against.
 *
 * A guide the engine will refuse must be refused here too, under the same category name.
 * Fixing one side of the grammar and not the other is the drift this table exists to catch:
 * tests/test_guide_meta.py runs guide_meta over the very same cases.
 */

import { describe, expect, it } from "vitest"

import {
  GUIDE_DESCRIPTION_MAX,
  GUIDE_MAX_BYTES,
  GUIDE_TAGS,
  guideProblem,
  guideProblemMessage,
} from "./guideMeta"
import cases from "@/test/fixtures/guideFrontmatter.json"

/** `{c*N}` → the character c, N times. */
const expand = (text: string) =>
  text.replace(/\{(.)\*(\d+)\}/gu, (_m, char: string, count: string) => char.repeat(Number(count)))

describe("guideProblem", () => {
  it.each(cases.cases.map((c) => [c.label, c.text, c.category] as const))(
    "%s → %s",
    (_label, text, category) => {
      expect(guideProblem(expand(text))).toBe(category)
    },
  )

  it("runs the whole shared table, so a shrunken fixture is visible", () => {
    expect(cases.cases.length).toBeGreaterThanOrEqual(33)
  })
})

describe("guideProblemMessage", () => {
  const CATEGORIES = ["frontmatter", "unknown-key", "description", "tags", "tag-value", "size"]

  it.each(CATEGORIES)("tells the author what to change for %s", (category) => {
    const message = guideProblemMessage(category)
    expect(message).not.toBe(category)
    expect(message.length).toBeGreaterThan(20)
  })

  it("names the tags a guide may carry, because that is the choice the author has to make", () => {
    for (const category of ["tags", "tag-value"]) {
      const message = guideProblemMessage(category)
      for (const tag of GUIDE_TAGS) expect(message).toContain(tag)
    }
  })

  it("quotes the cap it refused against", () => {
    expect(guideProblemMessage("description")).toContain(String(GUIDE_DESCRIPTION_MAX))
    expect(guideProblemMessage("size")).toContain(String(GUIDE_MAX_BYTES))
  })

  it("passes an unknown category through rather than inventing advice", () => {
    expect(guideProblemMessage("name")).toBe("name")
  })
})
