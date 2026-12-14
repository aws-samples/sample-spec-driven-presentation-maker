// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/** The hide rules; tests/test_styles_resolution.py holds the same cases for sdpm.knowledge.hidden. */
import { describe, expect, it } from "vitest"
import { canHide, hideError, updatedHidden, visibleOnly, type HideableItem } from "./hiddenBuiltins"

const ITEMS: HideableItem[] = [
  { name: "a", source: "builtin" },
  { name: "b", source: "user" },
  { name: "c", source: "builtin" },
]

describe("hideError", () => {
  it("refuses an own or unknown name and the last visible one", () => {
    expect(hideError(ITEMS, [], "a")).toBeNull()
    expect(hideError(ITEMS, [], "b")).toBe("Only a built-in can be hidden")
    expect(hideError(ITEMS, [], "zz")).toBe("Only a built-in can be hidden")
    const builtins = ITEMS.filter(i => i.source === "builtin")
    expect(hideError(builtins, ["c"], "a")).toBe("The last visible one cannot be hidden")
    expect(hideError(builtins, ["c"], "c")).toBeNull()
  })
})

describe("updatedHidden", () => {
  it("adds once and removes", () => {
    expect(updatedHidden(["a"], "c", true)).toEqual(["a", "c"])
    expect(updatedHidden(["a", "c"], "c", true)).toEqual(["a", "c"])
    expect(updatedHidden(["a", "c"], "a", false)).toEqual(["c"])
  })
})

describe("canHide / visibleOnly", () => {
  it("offers to hide a visible built-in unless it is the last one shown", () => {
    expect(canHide(ITEMS, ITEMS[0])).toBe(true)
    expect(canHide(ITEMS, ITEMS[1])).toBe(false)
    const lastOne = [{ name: "a", source: "builtin" as const }, { name: "c", source: "builtin" as const, hidden: true }]
    expect(canHide(lastOne, lastOne[0])).toBe(false)
    expect(visibleOnly(lastOne)).toEqual([lastOne[0]])
  })
})
