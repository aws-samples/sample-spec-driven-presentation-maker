// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/** Every reject code has a message in both locales; unknown codes get the generic one. */
import { describe, expect, it } from "vitest"

import en from "../../../messages/en.json"
import ja from "../../../messages/ja.json"
import { REJECT_CODES, rejectKey } from "./rejectReason"

describe("rejectReason", () => {
  it.each(REJECT_CODES)("%s has a message in en and ja", (code) => {
    const key = rejectKey(code).split(".")[1]
    expect(key).toBe(code)
    expect((en.assetRejects as Record<string, string>)[code]).toBeTruthy()
    expect((ja.assetRejects as Record<string, string>)[code]).toBeTruthy()
  })

  it("has no message key without a code", () => {
    expect(Object.keys(en.assetRejects).sort()).toEqual([...REJECT_CODES].sort())
    expect(Object.keys(ja.assetRejects).sort()).toEqual([...REJECT_CODES].sort())
  })

  it.each([undefined, null, "", "something_new", "__proto__"])("maps %j to unknown", (code) => {
    expect(rejectKey(code)).toBe("assetRejects.unknown")
  })
})
