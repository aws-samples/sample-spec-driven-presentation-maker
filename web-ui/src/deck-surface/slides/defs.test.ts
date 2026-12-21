// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * usedDefs picks what the engine's referenced_defs picks: both run
 * tests/fixtures/used_defs_cases.json (tests/test_used_defs_fixture.py on the Python side).
 * `expected` is the ids of the elements directly inside the returned `<defs>`, in order; `[]`
 * stands for `""` and `null` for `defs` returned unchanged.
 */

import fs from "fs"
import path from "path"
import { describe, expect, it } from "vitest"
import { usedDefs } from "./defs"

interface Case { name: string; defs: string; fragments: string[]; expected: string[] | null }

const repo = path.resolve(__dirname, "../../../..")
const CASES = JSON.parse(fs.readFileSync(path.join(repo, "tests/fixtures/used_defs_cases.json"), "utf-8")) as Case[]

describe("usedDefs", () => {
  it("has the shared cases", () => {
    expect(CASES.length).toBeGreaterThanOrEqual(6)
  })

  it.each(CASES.map((c) => [c.name, c] as const))("%s", (_name, { defs, fragments, expected }) => {
    const got = usedDefs(defs, fragments)
    if (expected === null) {
      expect(got).toBe(defs)
    } else if (expected.length === 0) {
      expect(got).toBe("")
    } else {
      const root = new DOMParser().parseFromString(got, "image/svg+xml").documentElement
      expect(root.localName).toBe("defs")
      expect([...root.children].map((el) => el.getAttribute("id"))).toEqual(expected)
    }
  })
})
