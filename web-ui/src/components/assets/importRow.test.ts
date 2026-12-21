// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
import { describe, expect, it } from "vitest"

import { testRules } from "@/test/assetRules"
import { importRow } from "@/test/importRows"
import { autoTags, effectiveTags, groupsOf, isDirty, newSourceIssue, screenOrder } from "./importRow"

const kindWords = new Set(["logo", "ろご", "photo", "写真"])
const rules = testRules()

describe("autoTags / effectiveTags", () => {
  it("takes the top folder and sub folders, not kind words, not dropped ones", () => {
    const row = importRow(1, { top: "プレゼン素材", folders: ["ロゴ", "office"], droppedAuto: ["office"] })
    expect(autoTags(row, new Set(), kindWords)).toEqual(["プレゼン素材"])
    expect(autoTags(row, new Set(["プレゼン素材"]), kindWords)).toEqual([])
  })

  it("puts folder tags before own tags, deduplicated", () => {
    const row = importRow(1, { top: "kit", ownTags: ["Kit", "brand"] })
    expect(effectiveTags(row, new Set(), kindWords, rules)).toEqual(["kit", "brand"])
  })
})

describe("isDirty", () => {
  it("is true after an edit or a folder tag taken off", () => {
    expect(isDirty([importRow(1)], new Set())).toBe(false)
    expect(isDirty([importRow(1, { edited: true })], new Set())).toBe(true)
    expect(isDirty([importRow(1)], new Set(["kit"]))).toBe(true)
  })
})

describe("groupsOf / screenOrder", () => {
  it("groups by folder only when some file is in a sub folder", () => {
    const flat = [importRow(1, { top: "kit" }), importRow(2, { top: "kit" })]
    expect(groupsOf(flat)).toBeNull()
    const rows = [
      importRow(1, { top: "kit", folders: ["logos"] }),
      importRow(2, { top: "kit" }),
      importRow(3, { top: "kit", folders: ["logos"] }),
      importRow(4),
    ]
    const groups = groupsOf(rows)!
    expect(groups.map((g) => [g.label, g.rows.map((r) => r.id)])).toEqual([
      ["logos", ["row-1", "row-3"]], ["kit", ["row-2"]], [null, ["row-4"]],
    ])
    expect(screenOrder(rows).map((r) => r.id)).toEqual(["row-1", "row-3", "row-2", "row-4"])
  })
})

describe("newSourceIssue", () => {
  it("names the rule a new source breaks", () => {
    expect(newSourceIssue("", rules, [])).toBeNull()
    expect(newSourceIssue("Acme Icons", rules, [])).toBe("pattern")
    expect(newSourceIssue("aws", rules, [])).toBe("reserved")
    expect(newSourceIssue("brand", rules, ["brand"])).toBe("taken")
    expect(newSourceIssue("acme-photos", rules, ["brand"])).toBeNull()
  })
})
