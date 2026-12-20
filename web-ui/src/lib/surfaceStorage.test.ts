// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0

import { afterEach, describe, expect, it, vi } from "vitest"
import { surfaceStorage } from "./surfaceStorage"

describe("surfaceStorage (the Web UI's storage port)", () => {
  afterEach(() => {
    vi.restoreAllMocks()
    localStorage.clear()
  })

  it("reads, writes and removes in localStorage", () => {
    expect(surfaceStorage.get("k")).toBeNull()
    surfaceStorage.set("k", "v")
    expect(localStorage.getItem("k")).toBe("v")
    expect(surfaceStorage.get("k")).toBe("v")
    surfaceStorage.set("k", null)
    expect(localStorage.getItem("k")).toBeNull()
  })

  it("never throws: a failed read is null, a failed write does nothing", () => {
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => { throw new DOMException("full", "QuotaExceededError") })
    vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => { throw new DOMException("denied", "SecurityError") })
    vi.spyOn(Storage.prototype, "removeItem").mockImplementation(() => { throw new DOMException("denied", "SecurityError") })
    expect(() => surfaceStorage.set("k", "v")).not.toThrow()
    expect(() => surfaceStorage.set("k", null)).not.toThrow()
    expect(surfaceStorage.get("k")).toBeNull()
  })
})
