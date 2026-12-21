// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/** What the UI offers to hide; the hide rules themselves are tested in tests/test_styles_resolution.py. */
import { describe, expect, it } from "vitest"
import { canHide, visibleOnly, type HideableItem } from "./hiddenBuiltins"

const ITEMS: HideableItem[] = [
  { name: "a", kind: "builtin" },
  { name: "b", kind: "user" },
  { name: "c", kind: "builtin" },
  { name: "d", kind: "org" },
]

describe("canHide / visibleOnly", () => {
  it("offers to hide a visible built-in or organisation item unless it is the last one shown", () => {
    expect(canHide(ITEMS, ITEMS[0])).toBe(true)
    expect(canHide(ITEMS, ITEMS[1])).toBe(false)
    expect(canHide(ITEMS, ITEMS[3])).toBe(true)
    const lastOne = [{ name: "a", kind: "builtin" as const }, { name: "c", kind: "builtin" as const, hidden: true }]
    expect(canHide(lastOne, lastOne[0])).toBe(false)
    expect(visibleOnly(lastOne)).toEqual([lastOne[0]])
  })
})
