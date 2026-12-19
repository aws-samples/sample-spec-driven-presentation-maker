// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
import { describe, expect, it } from "vitest"

import { testRules } from "@/test/assetRules"
import { assignKeys, keyFromName } from "./keys"

const pattern = testRules().assetNamePattern
const rows = (...names: (string | [string, string])[]) =>
  names.map((n, i) => (Array.isArray(n)
    ? { id: `r${i + 1}`, displayName: n[0], fixedKey: n[1], seq: i + 1 }
    : { id: `r${i + 1}`, displayName: n, seq: i + 1 }))

describe("keyFromName", () => {
  it.each([
    ["logo_final(2)", "logo_final-2"],
    ["IMG_0123", "img_0123"],
    ["  Office  Front!! ", "office-front"],
    ["ロゴ最終版", ""],
    ["スクリーンショット 2026-12-01 10.23.45", ""],
    ["2026-12-01", ""],
    ["ＬＯＧＯ", "logo"],
  ])("%s -> %s", (name, key) => {
    expect(keyFromName(name)).toBe(key)
  })

  it("cuts to 64 characters without a trailing '-'", () => {
    const key = keyFromName(`${"a".repeat(63)} b`)
    expect(key).toBe("a".repeat(63))
  })
})

describe("assignKeys", () => {
  it("numbers non-ASCII names by arrival after the largest asset-<n> of the destination", () => {
    const keys = assignKeys(rows("ロゴ最終版", "logo", "名称未設定-1"), ["asset-23", "asset-4"], pattern)
    expect([...keys.values()]).toEqual(["asset-24", "logo", "asset-26"])
  })

  it("adds -2 against the destination and earlier files", () => {
    const keys = assignKeys(rows("logo", "Logo", "mark"), ["logo", "mark"], pattern)
    expect([...keys.values()]).toEqual(["logo-2", "logo-3", "mark-2"])
  })

  it("keeps a manifest key that follows the rule", () => {
    const keys = assignKeys(rows(["Logo mark", "logo-mark"], ["ロゴ", "Bad Key"]), [], pattern)
    expect([...keys.values()]).toEqual(["logo-mark", "asset-2"])
  })

  it("makes keys that follow the rule", () => {
    const re = new RegExp(pattern)
    const keys = assignKeys(rows("logo_final(2)", "ロゴ", "--x--", "a".repeat(80)), ["a".repeat(64)], pattern)
    for (const key of keys.values()) expect(re.test(key)).toBe(true)
  })
})
