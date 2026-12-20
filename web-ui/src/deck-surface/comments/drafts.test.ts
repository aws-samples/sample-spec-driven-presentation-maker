// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0

import { beforeEach, describe, expect, it, vi } from "vitest"
import type { SurfaceStorage } from "@/deck-surface/ports"
import { guardedStorage, memoryStorage } from "@/deck-surface/state/storage"
import { draftsKey, loadDrafts, saveDrafts, type DraftState } from "./drafts"
import { frameName } from "./naming"

const frame = (name: string, text = "make it bigger") => ({ name, slide: "intro", rect: [10, 20, 300, 200] as [number, number, number, number], text })

describe("drafts storage", () => {
  let storage: SurfaceStorage
  beforeEach(() => { storage = memoryStorage() })

  it("round-trips per deck", () => {
    const state: DraftState = { seq: 2, frames: [frame("A"), frame("B", "@A と同じ色")] }
    saveDrafts(storage, "d1", state)
    expect(JSON.parse(storage.get("sdpm-review-drafts:d1")!)).toEqual({ v: 1, ...state })
    expect(loadDrafts(storage, "d1")).toEqual(state)
    expect(loadDrafts(storage, "d2")).toEqual({ seq: 0, frames: [] })
    expect(draftsKey("d1")).toBe("sdpm-review-drafts:d1")
  })

  it("drops corrupted or foreign values", () => {
    for (const raw of ["{not json", "[]", '{"v":2,"seq":1,"frames":[]}', '{"v":1,"seq":1,"frames":{}}',
      '{"v":1,"seq":1,"frames":[{"name":"a","slide":"x","rect":[0,0,1,1],"text":"t"}]}',
      '{"v":1,"seq":1,"frames":[{"name":"A","slide":"x","rect":[0,0,1],"text":"t"}]}']) {
      storage.set("sdpm-review-drafts:d1", raw)
      expect(loadDrafts(storage, "d1")).toEqual({ seq: 0, frames: [] })
    }
  })

  it("keeps frames without a comment", () => {
    storage.set("sdpm-review-drafts:d1", JSON.stringify({ v: 1, seq: 3, frames: [frame("A"), frame("C", "")] }))
    expect(loadDrafts(storage, "d1")).toEqual({ seq: 3, frames: [frame("A"), frame("C", "")] })
  })

  it("seq never falls behind a stored name, so deleted names are not reused", () => {
    storage.set("sdpm-review-drafts:d1", JSON.stringify({ v: 1, seq: 0, frames: [frame("C")] }))
    expect(loadDrafts(storage, "d1").seq).toBe(3)
    // A, B deleted after C was drawn: seq stays 3, the next name is D
    saveDrafts(storage, "d1", { seq: 3, frames: [] })
    expect(frameName(loadDrafts(storage, "d1").seq)).toBe("D")
  })

  it("keeps drawing when the storage port throws: the drafts stay in memory", () => {
    const broken: SurfaceStorage = {
      get: () => { throw new DOMException("denied", "SecurityError") },
      set: () => { throw new DOMException("full", "QuotaExceededError") },
    }
    const reported = vi.spyOn(console, "error").mockImplementation(() => {})
    const guarded = guardedStorage(broken)
    expect(() => saveDrafts(guarded, "d1", { seq: 1, frames: [frame("A")] })).not.toThrow()
    expect(loadDrafts(guarded, "d1")).toEqual({ seq: 1, frames: [frame("A")] })
    expect(reported).toHaveBeenCalledTimes(1)
    reported.mockRestore()
  })
})
