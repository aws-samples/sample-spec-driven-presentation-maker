// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
import { describe, expect, it } from "vitest"

import { mergeTagCounts, normTag, resolveTag, suggest, wordOf, type WordValue } from "./tagMatch"

const kindWords: WordValue[] = [
  { value: "icon", words: ["icon", "アイコン"] },
  { value: "logo", words: ["logo", "ロゴ"] },
  { value: "photo", words: ["photo", "写真"] },
  { value: "illustration", words: ["illustration", "イラスト"] },
  { value: "diagram", words: ["diagram", "図"] },
]
const bgWords: WordValue[] = [
  { value: "dark", words: ["dark", "暗い背景"] },
  { value: "light", words: ["light", "明るい背景"] },
]
const pool = mergeTagCounts(
  [
    { tag: "ブランド", count: 5, lastUsed: "2026-12-01T00:00:00Z" },
    { tag: "logo", count: 9, lastUsed: "2026-12-02T00:00:00Z" },
    { tag: "office", count: 2, lastUsed: "2026-12-03T00:00:00Z" },
    { tag: "interior", count: 2, lastUsed: "2026-11-01T00:00:00Z" },
  ],
  new Map(),
)
const run = (query: string, extra: Partial<Parameters<typeof suggest>[0]> = {}) =>
  suggest({ query, pool, have: [], kindWords, bgWords, pressed: () => false, ...extra })

describe("normTag", () => {
  it("folds width, case and katakana", () => {
    expect(normTag(" ＢＲＡＮＤ  キット ")).toBe("brand きっと")
  })
})

describe("suggest", () => {
  it("offers the most used tags on an empty field, never kind words", () => {
    expect(run("").tags.map((t) => t.tag)).toEqual(["ブランド", "office", "interior"])
    expect(run("").add).toBeUndefined()
  })

  it("matches by prefix after normalising", () => {
    expect(run("ぶら").tags).toEqual([{ tag: "ブランド", count: 5 }])
  })

  it("offers the kind, not a tag, for a kind word", () => {
    const out = run("Logo")
    expect(out.fixed).toEqual({ field: "kind", value: "logo" })
    expect(out.tags).toEqual([])
    expect(out.add).toBeUndefined()
    expect(run("ろ").fixed).toEqual({ field: "kind", value: "logo" })
  })

  it("offers no fixed chip when the prefix names two values or the value is set", () => {
    expect(run("i").fixed).toBeUndefined()
    expect(run("ロゴ", { pressed: (f, v) => f === "kind" && v === "logo" }).fixed).toBeUndefined()
  })

  it("offers a background word as the background and as a tag", () => {
    const out = run("dark")
    expect(out.fixed).toEqual({ field: "background", value: "dark" })
    expect(out.add).toBe("dark")
  })

  it("leaves out tags the field holds and the add line for an existing tag", () => {
    expect(run("off", { have: ["Office"] }).tags).toEqual([])
    expect(run("office").add).toBeUndefined()
  })

  it("orders by count, then recency", () => {
    expect(run("").tags.slice(1).map((t) => t.tag)).toEqual(["office", "interior"])
  })
})

describe("mergeTagCounts", () => {
  it("sums spellings and shows the most used one; import tags are newest", () => {
    const merged = mergeTagCounts(
      [{ tag: "Brand", count: 1, lastUsed: "" }, { tag: "brand", count: 3, lastUsed: "" }, { tag: "old", count: 1, lastUsed: "2026-01-01" }],
      new Map([["BRAND", 1], ["new", 1]]),
    )
    expect(merged.get("brand")).toMatchObject({ tag: "brand", count: 5 })
    expect(merged.get("new")!.at).toBeGreaterThan(merged.get("old")!.at)
  })
})

describe("resolveTag / wordOf", () => {
  it("takes the existing spelling", () => {
    expect(resolveTag(" Office ", pool)).toBe("office")
    expect(resolveTag("新しい", pool)).toBe("新しい")
  })

  it("names the kind or background of an exact word", () => {
    expect(wordOf("ロゴ", kindWords, bgWords)).toEqual({ field: "kind", value: "logo" })
    expect(wordOf("暗い背景", kindWords, bgWords)).toEqual({ field: "background", value: "dark" })
    expect(wordOf("ロ", kindWords, bgWords)).toBeNull()
  })
})
