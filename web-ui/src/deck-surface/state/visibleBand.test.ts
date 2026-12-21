// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0

import { afterEach, describe, expect, it, vi } from "vitest"
import { MAX_STRIPS, STRIP_PX, THRESHOLDS, bandOf, observeVisibleBand, stripCount, type Band } from "./visibleBand"

describe("visibleBand: the part of the surface that is on screen", () => {
  afterEach(() => {
    vi.unstubAllGlobals()
    document.body.replaceChildren()
  })

  it("lays one strip per 64 px of the root, 200 at most", () => {
    expect(stripCount(0)).toBe(0)
    expect(stripCount(-5)).toBe(0)
    expect(stripCount(Number.NaN)).toBe(0)
    expect(stripCount(1)).toBe(1)
    expect(stripCount(STRIP_PX)).toBe(1)
    expect(stripCount(STRIP_PX + 1)).toBe(2)
    expect(stripCount(1965)).toBe(31)
    expect(stripCount(1_000_000)).toBe(MAX_STRIPS)
  })

  it("the band spans the visible parts of the strips, as offsets from the root's top", () => {
    // The root starts 300 px above the viewport; strips are on screen from 0 to 700.
    const parts = [{ top: 0, bottom: 20 }, { top: 20, bottom: 84 }, { top: 660, bottom: 700 }]
    expect(bandOf(parts, { top: -300, height: 1965 })).toEqual({ top: 300, bottom: 1000, height: 1965 })
    expect(bandOf([], { top: 0, height: 100 })).toBeNull()
    expect(bandOf([{ top: 10, bottom: 10 }], { top: 0, height: 100 })).toBeNull()
  })

  it("the thresholds bound the error to a quarter of a strip", () => {
    expect(THRESHOLDS).toEqual([0, 0.25, 0.5, 0.75, 1])
    expect(STRIP_PX * (THRESHOLDS[1] - THRESHOLDS[0])).toBe(16)
  })

  it("reports nothing where there is no IntersectionObserver (the notice stays at the root's bottom)", () => {
    vi.stubGlobal("IntersectionObserver", undefined)
    const root = document.body.appendChild(document.createElement("div"))
    const onBand = vi.fn()
    const stop = observeVisibleBand(root, onBand)
    expect(root.childElementCount).toBe(0)
    stop()
    expect(onBand).not.toHaveBeenCalled()
  })

  it("watches strips laid down the root and reports the band as they come on screen", () => {
    type Entry = { target: Element; isIntersecting: boolean; intersectionRect: { top: number; bottom: number } }
    let deliver: (entries: Entry[]) => void = () => {}
    const observed = new Set<Element>()
    let resized: () => void = () => {}
    vi.stubGlobal("IntersectionObserver", class {
      constructor(callback: (entries: Entry[]) => void, public options: { threshold: number[]; root?: Element }) { deliver = callback }
      observe(el: Element) { observed.add(el) }
      unobserve(el: Element) { observed.delete(el) }
      disconnect() { observed.clear() }
    })
    vi.stubGlobal("ResizeObserver", class {
      constructor(callback: () => void) { resized = callback }
      observe() {}
      disconnect() {}
    })
    const root = document.body.appendChild(document.createElement("div"))
    let height = 200
    Object.defineProperty(root, "offsetHeight", { get: () => height })
    vi.spyOn(root, "getBoundingClientRect").mockImplementation(() => ({ top: -100, height } as DOMRect))

    const bands: (Band | null)[] = []
    const stop = observeVisibleBand(root, (band) => bands.push(band))
    const host = root.querySelector<HTMLElement>("[data-surface-band]")!
    expect(host.getAttribute("aria-hidden")).toBe("true")
    expect(host.childElementCount).toBe(4)
    expect(observed.size).toBe(4)
    expect([...host.children].map((strip) => (strip as HTMLElement).style.top)).toEqual(["0px", "64px", "128px", "192px"])

    const strips = [...host.children]
    deliver([
      { target: strips[1], isIntersecting: true, intersectionRect: { top: 0, bottom: 28 } },
      { target: strips[2], isIntersecting: true, intersectionRect: { top: 28, bottom: 92 } },
    ])
    expect(bands.at(-1)).toEqual({ top: 100, bottom: 192, height: 200 })
    deliver([{ target: strips[1], isIntersecting: false, intersectionRect: { top: 0, bottom: 0 } }])
    expect(bands.at(-1)).toEqual({ top: 128, bottom: 192, height: 200 })

    // The root grows and shrinks: strips follow.
    height = 330
    resized()
    expect(host.childElementCount).toBe(6)
    expect(bands.at(-1)).toEqual({ top: 128, bottom: 192, height: 330 })
    height = 64
    resized()
    expect(host.childElementCount).toBe(1)
    expect(observed.size).toBe(1)

    stop()
    expect(root.querySelector("[data-surface-band]")).toBeNull()
    expect(observed.size).toBe(0)
  })
})
