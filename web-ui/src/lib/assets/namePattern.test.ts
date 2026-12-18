// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
import { describe, expect, it } from "vitest"

import { patternNames } from "./namePattern"

const tokens = { numberToken: "{番号}", nameToken: "{元の名前}" }

describe("patternNames", () => {
  it("numbers from the start, skipping names already used", () => {
    expect(patternNames("office-{番号}", 1, ["a", "b", "c"], tokens, new Set(["office-2"]))).toEqual(["office-1", "office-3", "office-4"])
  })

  it("puts in the original name", () => {
    expect(patternNames("{元の名前}_{番号}", 5, ["IMG_1", "IMG_2"], tokens, new Set())).toEqual(["IMG_1_5", "IMG_2_6"])
  })

  it("gives every file the same name without a number token", () => {
    expect(patternNames("チーム写真", 1, ["a", "b"], tokens, new Set(["チーム写真"]))).toEqual(["チーム写真", "チーム写真"])
  })
})
