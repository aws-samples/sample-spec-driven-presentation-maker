// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * One slide of a style: its document in a frame with no scripts that nothing can press or
 * focus, drawn at 1920 × 1080 and scaled to the width of its box, its document opened with the
 * style frames' policy.
 */

import { afterEach, describe, expect, it, vi } from "vitest"
import { render, screen } from "@testing-library/react"
import { ScaledFrame } from "./ScaledFrame"
import { STYLE_FRAME_POLICY, styleFrameDoc } from "./styleFrame"

describe("ScaledFrame", () => {
  afterEach(() => { vi.restoreAllMocks() })

  it("draws the document in a frame with no scripts that cannot be pressed or focused", () => {
    render(<ScaledFrame srcDoc="<p>slide</p>" title="Cover" />)
    const frame = screen.getByTitle("Cover")
    expect(frame.tagName).toBe("IFRAME")
    expect(frame.getAttribute("sandbox")).toBe("")
    expect(frame.getAttribute("srcdoc")).toBe(styleFrameDoc("<p>slide</p>"))
    expect(frame.hasAttribute("src")).toBe(false)
    expect(frame.tabIndex).toBe(-1)
    expect(frame.classList.contains("pointer-events-none")).toBe(true)
  })

  it("opens the document with the style frames' policy, once, after a leading doctype", () => {
    const meta = `<meta http-equiv="Content-Security-Policy" content="${STYLE_FRAME_POLICY}">`
    const { rerender } = render(<ScaledFrame srcDoc="<!DOCTYPE html><html><body>x</body></html>" title="Cover" />)
    expect(screen.getByTitle("Cover").getAttribute("srcdoc")).toBe(`<!DOCTYPE html>${meta}<html><body>x</body></html>`)
    rerender(<ScaledFrame srcDoc={`<!DOCTYPE html>${meta}<p>x</p>`} title="Cover" />)
    expect(screen.getByTitle("Cover").getAttribute("srcdoc")).toBe(`<!DOCTYPE html>${meta}<p>x</p>`)
  })

  it("is 1920 × 1080 inside, scaled to the width of its box", () => {
    vi.spyOn(HTMLDivElement.prototype, "getBoundingClientRect").mockReturnValue(
      { width: 480, height: 270, top: 0, left: 0, right: 480, bottom: 270, x: 0, y: 0, toJSON: () => ({}) } as DOMRect,
    )
    render(<ScaledFrame srcDoc="<p>slide</p>" title="Cover" />)
    const inner = screen.getByTitle("Cover").parentElement as HTMLElement
    expect(inner.style.width).toBe("1920px")
    expect(inner.style.height).toBe("1080px")
    expect(inner.style.transform).toBe("scale(0.25)")
    expect(inner.classList.contains("pointer-events-none")).toBe(true)
  })
})
