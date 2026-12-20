// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0

import { afterEach, describe, expect, it, vi } from "vitest"
import { FLIP_EASING, FLIP_MS, measure, play } from "./flip"

function rows(...tops: number[]) {
  const container = document.createElement("div")
  const elements = tops.map((top) => {
    const element = document.createElement("div")
    element.dataset.flip = ""
    let current = top
    element.getBoundingClientRect = () => ({ left: 0, top: current, width: 100, height: 40, right: 100, bottom: current + 40, x: 0, y: current, toJSON: () => ({}) })
    const animate = vi.fn()
    Object.assign(element, { animate, moveTo: (next: number) => { current = next } })
    container.append(element)
    return element as unknown as HTMLElement & { animate: ReturnType<typeof vi.fn>; moveTo(top: number): void }
  })
  return { container, elements }
}

const reduceMotion = (on: boolean) => {
  window.matchMedia = vi.fn().mockReturnValue({ matches: on }) as unknown as typeof window.matchMedia
}

describe("moving rows into their new places", () => {
  afterEach(() => { vi.restoreAllMocks() })

  it("slides each moved element from its old place in 180 ms", () => {
    reduceMotion(false)
    const { container, elements: [a, b] } = rows(0, 40)
    const before = measure(container)
    a.moveTo(40)
    b.moveTo(0)
    play(container, before)
    expect(a.animate).toHaveBeenCalledWith(
      [{ transform: "translate(0px, -40px)" }, { transform: "translate(0, 0)" }],
      { duration: FLIP_MS, easing: FLIP_EASING },
    )
    expect(b.animate.mock.calls[0][0][0]).toEqual({ transform: "translate(0px, 40px)" })
    expect(FLIP_MS).toBe(180)
    expect(FLIP_EASING).toBe("cubic-bezier(.2,.8,.2,1)")
  })

  it("leaves still elements and new ones alone", () => {
    reduceMotion(false)
    const { container, elements: [a] } = rows(0)
    const before = measure(container)
    const { elements: [fresh] } = rows(80)
    container.append(fresh)
    play(container, before)
    expect(a.animate).not.toHaveBeenCalled()
    expect(fresh.animate).not.toHaveBeenCalled()
  })

  it("moves nothing when the reader prefers reduced motion", () => {
    reduceMotion(true)
    const { container, elements: [a] } = rows(0)
    const before = measure(container)
    a.moveTo(40)
    play(container, before)
    expect(a.animate).not.toHaveBeenCalled()
  })
})
