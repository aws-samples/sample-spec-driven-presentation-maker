// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * The outline read the same in TypeScript and Python: tests/fixtures/outline_cases.json holds
 * outline texts and what Python's parse_outline_entries makes of them (tests/test_outline_cases.py
 * runs the same file). The read-only parser must give the same entries, and the editing model
 * must write every text back byte for byte and see the same slides and chapters in it.
 */
import fs from "fs"
import path from "path"
import { describe, expect, it } from "vitest"
import { parseOutline, type OutlineEntry } from "./outlineParser"
import { parseOutlineDocument, serializeOutline } from "./outlineDocument"
import { RESERVED_SLUGS } from "./checks"

interface Fixture {
  reserved_slugs: string[]
  cases: { name: string; text: string; entries: OutlineEntry[] }[]
}

const fixture = JSON.parse(
  fs.readFileSync(path.resolve(process.cwd(), "../tests/fixtures/outline_cases.json"), "utf-8"),
) as Fixture

describe("outline_cases.json", () => {
  it("has the cases", () => {
    expect(fixture.cases.length).toBeGreaterThanOrEqual(14)
  })

  it("reserves the slugs Python reserves", () => {
    expect([...RESERVED_SLUGS].sort()).toEqual(fixture.reserved_slugs)
  })

  describe.each(fixture.cases)("$name", ({ text, entries }) => {
    it("parseOutline gives Python's entries", () => {
      expect(parseOutline(text)).toEqual(entries)
    })

    it("the document model writes the text back byte for byte", () => {
      expect(serializeOutline(parseOutlineDocument(text))).toBe(text)
    })

    it("the document model sees the same slides and chapters", () => {
      const fromDocument = parseOutlineDocument(text).nodes.flatMap((node): OutlineEntry[] => {
        if (node.type === "slide") {
          return [{ type: "slide", slug: node.slug, message: node.message, subItems: node.subItems.map(({ key, value }) => ({ key, value })) }]
        }
        if (node.type === "section") return [{ type: "section", title: node.title }]
        return []
      })
      expect(fromDocument).toEqual(entries.filter((entry) => entry.type !== "prose"))
    })
  })
})
