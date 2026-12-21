// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0

import { afterEach, describe, expect, it, vi } from "vitest"
import { act } from "@testing-library/react"
import { renderWithIntl } from "@/test/renderWithIntl"
import { SvgSlide, type SvgContent } from "./SvgSlide"

const content = (change: Partial<SvgContent> = {}): SvgContent => ({
  kind: "svg", stamp: "1", viewBox: "0 0 100 50", bgFill: "#123456", bgSvg: null,
  defs: '<linearGradient id="g"/><linearGradient id="unused"/>',
  parts: [
    { svg: '<rect id="r" fill="url(#g)" onclick="alert(1)"/>', cls: "Shape", bbox: { x: 0, y: 0, w: 10, h: 10 }, changed: false, chars: 0 },
    { svg: '<text id="t"><tspan>Hello</tspan></text>', cls: "TitleText", bbox: { x: 10, y: 10, w: 50, h: 10 }, changed: true, chars: 5 },
  ],
  blocks: [],
  ...change,
})

describe("SvgSlide", () => {
  afterEach(() => { vi.useRealTimers() })

  it("places the safe nodes: background, the defs the slide uses, each part in its group", () => {
    const { container } = renderWithIntl(<SvgSlide content={content()} />)
    const svg = container.querySelector("svg")!
    expect(svg.getAttribute("viewBox")).toBe("0 0 100 50")
    expect(svg.querySelector("rect:not([id])")?.getAttribute("fill")).toBe("#123456")
    expect(svg.querySelector("#g")).not.toBeNull()
    expect(svg.querySelector("#unused")).toBeNull()
    expect([...svg.querySelectorAll("g[data-index]")].map((g) => g.getAttribute("data-part-key"))).toEqual(["id:r", "id:t"])
    expect(svg.querySelector("#r")?.getAttribute("onclick")).toBeNull()
  })

  it("draws the changed parts when asked, and they end in their final state", () => {
    vi.useFakeTimers()
    const onDrawing = vi.fn()
    const { container } = renderWithIntl(<SvgSlide content={content()} draw onDrawing={onDrawing} />)
    const title = container.querySelector('g[data-index="1"]') as SVGGElement
    expect(title.style.opacity).toBe("0")
    expect(onDrawing).toHaveBeenLastCalledWith(true)
    // The cursor carries the agent's name, built as nodes.
    act(() => { vi.advanceTimersByTime(10) })
    expect(container.textContent).toContain("Layout")
    act(() => { vi.advanceTimersByTime(5000) })
    expect(title.style.opacity).toBe("1")
    expect(onDrawing).toHaveBeenLastCalledWith(false)
  })

  it("with reduced motion, or not asked, it is drawn in its final state at once", () => {
    const onDrawing = vi.fn()
    const { container } = renderWithIntl(<SvgSlide content={content()} draw reducedMotion onDrawing={onDrawing} />)
    expect((container.querySelector('g[data-index="1"]') as SVGGElement).style.opacity).toBe("")
    expect(onDrawing).not.toHaveBeenCalled()
  })

  it("stopping a drawing puts every part in its final state", () => {
    vi.useFakeTimers()
    const { container, rerender } = renderWithIntl(<SvgSlide content={content()} draw />)
    act(() => { vi.advanceTimersByTime(700) })
    const before = container.querySelector('g[data-index="1"]') as SVGGElement
    rerender(<SvgSlide content={content()} draw={false} />)
    expect(before.querySelector("tspan")?.textContent).toBe("Hello")
    expect(before.style.opacity).toBe("1")
  })

  it("counts the images it could not show, and says when the slide cannot be drawn", () => {
    const onBlanked = vi.fn()
    renderWithIntl(<SvgSlide content={content({ parts: [{ svg: '<image href="https://x/a.png"/>', cls: null, bbox: null, changed: false, chars: 0 }] })} onBlanked={onBlanked} />)
    expect(onBlanked).toHaveBeenCalledWith(1)
    const { container } = renderWithIntl(<SvgSlide content={content({ parts: [{ svg: "<g>", cls: null, bbox: null, changed: false, chars: 0 }] })} />)
    expect(container.textContent).toContain("Couldn't read this slide")
  })
})
