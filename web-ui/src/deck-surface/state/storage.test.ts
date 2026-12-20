// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0

import { afterEach, describe, expect, it, vi } from "vitest"
import type { SurfaceStorage } from "@/deck-surface/ports"
import { guardedStorage, memoryStorage } from "./storage"

describe("the surface's storage", () => {
  afterEach(() => { vi.restoreAllMocks() })

  it("memory keeps a value until it is set to null", () => {
    const storage = memoryStorage()
    expect(storage.get("k")).toBeNull()
    storage.set("k", "v")
    expect(storage.get("k")).toBe("v")
    storage.set("k", null)
    expect(storage.get("k")).toBeNull()
  })

  it("without a port, values live in memory", () => {
    const storage = guardedStorage(undefined)
    storage.set("k", "v")
    expect(storage.get("k")).toBe("v")
  })

  it("reads and writes through the port", () => {
    const port = memoryStorage()
    port.set("seen", "before")
    const storage = guardedStorage(port)
    expect(storage.get("seen")).toBe("before")
    storage.set("k", "v")
    expect(port.get("k")).toBe("v")
    storage.set("k", null)
    expect(port.get("k")).toBeNull()
  })

  it("a port that keeps nothing still reads back what was set, from memory", () => {
    const port: SurfaceStorage = { get: () => null, set: () => {} }
    const storage = guardedStorage(port)
    storage.set("k", "v")
    expect(storage.get("k")).toBe("v")
    storage.set("k", null)
    expect(storage.get("k")).toBeNull()
  })

  it("a port that throws is reported once and replaced by memory, with what was written", () => {
    const error = vi.spyOn(console, "error").mockImplementation(() => {})
    let broken = false
    const inner = memoryStorage()
    const port: SurfaceStorage = {
      get: (key) => { if (broken) throw new Error("denied"); return inner.get(key) },
      set: (key, value) => { if (broken) throw new Error("full"); inner.set(key, value) },
    }
    const storage = guardedStorage(port)
    storage.set("a", "1")
    broken = true
    expect(storage.get("a")).toBe("1")
    storage.set("b", "2")
    expect(storage.get("b")).toBe("2")
    expect(error).toHaveBeenCalledTimes(1)
  })
})
