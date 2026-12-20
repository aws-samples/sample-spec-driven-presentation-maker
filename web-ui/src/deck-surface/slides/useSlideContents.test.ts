// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0

import { describe, expect, it } from "vitest"
import { act, renderHook, waitFor } from "@testing-library/react"
import { PORT_SETS } from "@/deck-surface/testing/memoryPorts"
import type { SlideContent } from "@/deck-surface/ports"
import { CONTENTS_KEPT, useSlideContents } from "./useSlideContents"

describe.each(PORT_SETS)("useSlideContents ($name ports)", ({ make }) => {
  it("reads a slide and stamp once, the stage at once", async () => {
    const m = make()
    const { result } = renderHook(() => useSlideContents(m.ports.loadSlide, true))
    act(() => { result.current.load("a", "1"); result.current.load("a", "1") })
    await waitFor(() => expect(result.current.get("a", "1")).toEqual({ status: "ready", content: { kind: "none", reason: "no-preview" } }))
    act(() => result.current.load("a", "1"))
    expect(m.calls.filter((c) => c.port === "loadSlide")).toHaveLength(1)
  })

  it("reads thumbnails one at a time, only while active", async () => {
    const m = make()
    const pending: (() => void)[] = []
    const slow = (slug: string, stamp: string) => new Promise<SlideContent>((resolve) => {
      m.calls.push({ port: "loadSlide", args: [slug, stamp] })
      pending.push(() => resolve({ kind: "none", reason: "no-preview" }))
    })
    const { result, rerender } = renderHook(({ active }) => useSlideContents(slow, active), { initialProps: { active: false } })
    act(() => { result.current.queue("a", "1"); result.current.queue("b", "1") })
    expect(m.calls).toHaveLength(0)
    rerender({ active: true })
    expect(m.calls.map((c) => c.args[0])).toEqual(["a"])
    await act(async () => { pending.shift()!() })
    expect(m.calls.map((c) => c.args[0])).toEqual(["a", "b"])
  })

  it("a failure stays until retry or a new stamp", async () => {
    let fail = true
    const load = async (): Promise<SlideContent> => {
      if (fail) throw new Error("nope")
      return { kind: "none", reason: "no-preview" }
    }
    const { result } = renderHook(() => useSlideContents(load, true))
    act(() => result.current.load("a", "1"))
    await waitFor(() => expect(result.current.get("a", "1")).toEqual({ status: "failed", message: "nope" }))
    fail = false
    act(() => result.current.load("a", "1"))
    expect(result.current.get("a", "1")?.status).toBe("failed")
    act(() => result.current.retry("a", "1"))
    await waitFor(() => expect(result.current.get("a", "1")?.status).toBe("ready"))
  })

  it(`keeps at most ${CONTENTS_KEPT}, the oldest going first`, async () => {
    const m = make()
    const { result } = renderHook(() => useSlideContents(m.ports.loadSlide, true))
    act(() => { for (let i = 0; i <= CONTENTS_KEPT; i++) result.current.load(`s${i}`, "1") })
    await waitFor(() => expect(result.current.get(`s${CONTENTS_KEPT}`, "1")?.status).toBe("ready"))
    expect(result.current.get("s0", "1")).toBeUndefined()
    expect(result.current.get("s1", "1")?.status).toBe("ready")
  })
})
