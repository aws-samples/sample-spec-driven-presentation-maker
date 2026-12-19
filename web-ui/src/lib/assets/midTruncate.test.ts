// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
import { describe, expect, it } from "vitest"

import { midTruncate } from "./midTruncate"

describe("midTruncate", () => {
  it("keeps short names", () => {
    expect(midTruncate("IMG_0123")).toBe("IMG_0123")
  })

  it("keeps the end of a long name", () => {
    const out = midTruncate("スクリーンショット 2026-12-01 10.23.45")
    expect(out).toContain("…")
    expect(out.endsWith("10.23.45")).toBe(true)
  })
})
