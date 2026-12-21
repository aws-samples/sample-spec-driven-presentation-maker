// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/** The two background buttons: each toggles on its own, both pressed is "both", neither is "". */

import { describe, expect, it } from "vitest"
import { toggleBackground } from "./AssetBackgroundButtons"

describe("toggleBackground", () => {
  it.each([
    ["", "dark", "dark"],
    ["", "light", "light"],
    ["dark", "light", "both"],
    ["light", "dark", "both"],
    ["both", "dark", "light"],
    ["both", "light", "dark"],
    ["dark", "dark", ""],
    ["light", "light", ""],
    ["grey", "dark", "dark"],
  ] as const)("%s + %s → %s", (value, side, next) => {
    expect(toggleBackground(value, side)).toBe(next)
  })
})
