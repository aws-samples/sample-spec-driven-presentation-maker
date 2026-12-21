// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
import { describe, expect, it } from "vitest"

import { firstWithSameContent, sha256Hex } from "./contentHash"

describe("contentHash", () => {
  it("hashes bytes", async () => {
    expect(await sha256Hex(new Blob(["abc"]))).toBe("ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad")
  })

  it("points each later copy at the first file with the same bytes", () => {
    const map = firstWithSameContent([
      { id: "a", hash: "1" }, { id: "b", hash: "2" }, { id: "c", hash: "1" }, { id: "d", hash: "" }, { id: "e", hash: "1" },
    ])
    expect([...map]).toEqual([["c", "a"], ["e", "a"]])
  })
})
