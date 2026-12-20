// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * A slide asked for from a search result is kept until the deck surface has handled it
 * (`pendingReveal` / `clearPendingReveal`), and forgotten when the reader goes elsewhere.
 */

import { afterEach, describe, expect, it, vi } from "vitest"
import { act, renderHook } from "@testing-library/react"

vi.mock("@/services/deckService", () => ({ getDeck: vi.fn() }))

import { useWorkspace } from "./useWorkspace"

function moveHash(hash: string) {
  window.location.hash = hash
  window.dispatchEvent(new HashChangeEvent("hashchange"))
}

describe("useWorkspace — pendingReveal", () => {
  afterEach(() => { window.location.hash = "" })

  const mount = () => renderHook(() => useWorkspace("tok", false))

  it("opening a deck at a slide asks for that slide, each request with the next seq", () => {
    const { result } = mount()
    expect(result.current.pendingReveal).toBeNull()
    act(() => result.current.openDeck("d1?slide=intro"))
    expect(result.current.pendingReveal).toEqual({ deckId: "d1", slug: "intro", seq: 1 })
    act(() => result.current.openDeck("d1?slide=intro"))
    expect(result.current.pendingReveal).toEqual({ deckId: "d1", slug: "intro", seq: 2 })
  })

  it("opening a deck without a slide asks for none", () => {
    const { result } = mount()
    act(() => result.current.openDeck("d1?slide=intro"))
    act(() => result.current.openDeck("d2"))
    expect(result.current.pendingReveal).toBeNull()
  })

  it("is cleared only for the same seq", () => {
    const { result } = mount()
    act(() => result.current.openDeck("d1?slide=intro"))
    act(() => result.current.openDeck("d1?slide=sales"))
    act(() => result.current.clearPendingReveal(1))
    expect(result.current.pendingReveal).toEqual({ deckId: "d1", slug: "sales", seq: 2 })
    act(() => result.current.clearPendingReveal(2))
    expect(result.current.pendingReveal).toBeNull()
  })

  it("is forgotten on the list and when the hash moves to another deck, kept for the same deck", () => {
    const { result } = mount()
    act(() => result.current.openDeck("d1?slide=intro"))
    act(() => moveHash("d1"))
    expect(result.current.pendingReveal?.slug).toBe("intro")
    act(() => moveHash("d2"))
    expect(result.current.pendingReveal).toBeNull()

    act(() => result.current.openDeck("d2?slide=intro"))
    act(() => result.current.navigateToList())
    expect(result.current.pendingReveal).toBeNull()
  })
})
