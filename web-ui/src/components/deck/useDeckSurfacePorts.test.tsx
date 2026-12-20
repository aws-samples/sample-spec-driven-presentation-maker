// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0

import { beforeEach, describe, expect, it, vi } from "vitest"
import { renderHook } from "@testing-library/react"

const { createReview } = vi.hoisted(() => ({ createReview: vi.fn() }))
vi.mock("@/services/deckService", () => ({ createReview }))

import { surfaceStorage } from "@/lib/surfaceStorage"
import { useDeckSurfacePorts, type DeckSurfacePortsInput } from "./useDeckSurfacePorts"

const OPEN: DeckSurfacePortsInput = { deckId: "d1", canChat: true, isMobile: false, idToken: "tok" }
const submission = { note: "overall", comments: [{ name: "A", slide: "intro", rect: [0, 0, 10, 10] as [number, number, number, number], text: "bigger" }] }

describe("useDeckSurfacePorts", () => {
  beforeEach(() => { vi.clearAllMocks() })

  it("submitComments creates the review through the API for the open deck", async () => {
    createReview.mockResolvedValue({ id: "20261101-102000-a1b2", message: "[review:20261101-102000-a1b2] …" })
    const { result } = renderHook(() => useDeckSurfacePorts(OPEN))
    await expect(result.current.submitComments!(submission)).resolves.toEqual({ id: "20261101-102000-a1b2", message: "[review:20261101-102000-a1b2] …" })
    expect(createReview).toHaveBeenCalledWith("d1", submission, "tok")
  })

  it("a failure of the API reaches the surface as the rejection", async () => {
    createReview.mockRejectedValue(new Error("boom"))
    const { result } = renderHook(() => useDeckSurfacePorts(OPEN))
    await expect(result.current.submitComments!(submission)).rejects.toThrow("boom")
  })

  it.each([
    ["no deck is open", { deckId: null }],
    ["the reader cannot chat with the deck", { canChat: false }],
    ["the window is phone-sized", { isMobile: true }],
  ])("leaves submitComments out when %s", (_why, change) => {
    const { result } = renderHook(() => useDeckSurfacePorts({ ...OPEN, ...change }))
    expect(result.current.submitComments).toBeUndefined()
  })

  it("storage is the browser's, and the ports keep their identity between renders", () => {
    const { result, rerender } = renderHook((input: DeckSurfacePortsInput) => useDeckSurfacePorts(input), { initialProps: OPEN })
    expect(result.current.storage).toBe(surfaceStorage)
    const first = result.current
    rerender({ ...OPEN })
    expect(result.current).toBe(first)
    rerender({ ...OPEN, deckId: "d2" })
    expect(result.current.submitComments).not.toBe(first.submitComments)
  })
})
