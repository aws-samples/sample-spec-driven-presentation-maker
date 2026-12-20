// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * How the deck's reading went, for the deck surface (`loadFailures`, `loadError`, `reload`):
 * the readings that failed before the first one that worked, counted again for each deck.
 */

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { act, renderHook } from "@testing-library/react"

const { getDeck } = vi.hoisted(() => ({ getDeck: vi.fn() }))
vi.mock("@/services/deckService", () => ({ getDeck }))

import { useWorkspace } from "./useWorkspace"

const deck = (deckId: string) => ({ deckId, name: "Deck", slideOrder: [], slides: [], pptxUrl: null, updatedAt: "" })
const settle = () => act(async () => { for (let i = 0; i < 5; i++) await Promise.resolve() })
const advance = (ms: number) => act(async () => { await vi.advanceTimersByTimeAsync(ms) })

describe("useWorkspace — the deck's reading", () => {
  beforeEach(() => {
    vi.useFakeTimers()
    getDeck.mockReset()
    window.location.hash = "#d1"
  })
  afterEach(() => {
    vi.useRealTimers()
    window.location.hash = ""
  })

  it("counts the failures one after the other with the last reason, and starts again when a reading works", async () => {
    getDeck.mockRejectedValue(new Error("HTTP 404"))
    const { result } = renderHook(() => useWorkspace("tok", true))
    await settle()
    expect(result.current.loadFailures).toBe(1)
    expect(result.current.loadError).toBe("HTTP 404")
    await advance(1000)
    await advance(2000)
    await advance(4000)
    await advance(6000)
    expect(result.current.loadFailures).toBe(5)
    getDeck.mockResolvedValue(deck("d1"))
    await advance(6000)
    expect(result.current.deck?.deckId).toBe("d1")
    expect(result.current.loadFailures).toBe(0)
    expect(result.current.loadError).toBe("")
    // Once read, a failure waits for the next poll without being counted.
    getDeck.mockRejectedValue(new Error("HTTP 500"))
    await advance(6000)
    expect(result.current.loadFailures).toBe(0)
  })

  it("starts counting again for another deck", async () => {
    getDeck.mockRejectedValue(new Error("HTTP 403"))
    const { result } = renderHook(() => useWorkspace("tok", true))
    await settle()
    await advance(1000)
    expect(result.current.loadFailures).toBe(2)
    act(() => {
      window.location.hash = "#d2"
      window.dispatchEvent(new HashChangeEvent("hashchange"))
    })
    expect(result.current.loadFailures).toBe(0)
    await settle()
    expect(result.current.loadFailures).toBe(1)
  })

  it("reload reads at once, without waiting for the next poll", async () => {
    getDeck.mockRejectedValue(new Error("HTTP 404"))
    const { result } = renderHook(() => useWorkspace("tok", true))
    await settle()
    await advance(1000)
    await advance(2000)
    expect(getDeck).toHaveBeenCalledTimes(3)
    getDeck.mockResolvedValue(deck("d1"))
    act(() => result.current.reload())
    await settle()
    expect(getDeck).toHaveBeenCalledTimes(4)
    expect(result.current.deck?.deckId).toBe("d1")
  })
})
