// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
import { describe, expect, it } from "vitest"
import { isLongText, LONG_TEXT_CHARS } from "./longText"

describe("isLongText", () => {
  it("keeps 200 characters in the input and turns 201 into a snippet", () => {
    expect(LONG_TEXT_CHARS).toBe(200)
    expect(isLongText("a".repeat(200))).toBe(false)
    expect(isLongText("a".repeat(201))).toBe(true)
  })
})
