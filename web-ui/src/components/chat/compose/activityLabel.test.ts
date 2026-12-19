// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0

import { describe, expect, it } from "vitest"
import { activityLabel } from "./activityLabel"

describe("activityLabel search_assets", () => {
  it("names the searches of queries", () => {
    expect(activityLabel("search_assets", { queries: ["aws lambda", " ", "ロゴ"] })).toBe('Searching icons: "aws lambda / ロゴ"')
    expect(activityLabel("search_assets", { queries: "logo" })).toBe('Searching icons: "logo"')
  })

  it("labels a call without searches", () => {
    expect(activityLabel("search_assets", { queries: [] })).toBe("Searching icons")
    expect(activityLabel("search_assets", {})).toBe("Searching icons")
  })

  it("still labels recorded calls that used query", () => {
    expect(activityLabel("search_assets", { query: "cloud" })).toBe('Searching icons: "cloud"')
    expect(activityLabel("search_icons", { keyword: "cloud" })).toBe('Searching icons: "cloud"')
  })
})
