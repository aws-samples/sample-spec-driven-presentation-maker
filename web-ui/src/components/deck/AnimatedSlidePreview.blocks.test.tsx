// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
import { act, waitFor } from "@testing-library/react"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { renderWithIntl } from "@/test/renderWithIntl"
import { AnimatedSlidePreview } from "./AnimatedSlidePreview"
import { resetAnimationSchedulerForTests } from "./animationScheduler"

const BLOCK_URL = "https://bucket.s3.ap-northeast-1.amazonaws.com/html/d1/block/gauge_2_0.html?X-Amz-Signature=1"
const defs = { version: 1, defs: "<defs />" }
const compose = {
  version: 1,
  viewBox: "0 0 1920 1080",
  bgFill: "#000",
  bgSvg: null,
  components: [{
    class: "Graphic",
    bbox: { x: 480, y: 270, w: 960, h: 540 },
    text: "",
    svg: '<image x="480" y="270" width="960" height="540" />',
    changed: true,
  }],
  blocks: [{ x: 0.25, y: 0.25, width: 0.5, height: 0.5 }],
}

let observed: ((entries: Partial<IntersectionObserverEntry>[]) => void) | null = null
let target: Element | null = null

function show(visible: boolean) {
  act(() => observed?.([{ target: target!, isIntersecting: visible, intersectionRatio: visible ? 1 : 0 }]))
}

beforeEach(() => {
  resetAnimationSchedulerForTests()
  vi.stubGlobal("fetch", vi.fn((input: string | URL | Request) => {
    const data = String(input).includes("defs") ? defs : compose
    return Promise.resolve({ ok: true, json: () => Promise.resolve(data) })
  }))
  // Reduced motion: the slide is drawn in its final state at once
  vi.stubGlobal("matchMedia", vi.fn(() => ({
    matches: true, media: "", onchange: null,
    addListener: vi.fn(), removeListener: vi.fn(),
    addEventListener: vi.fn(), removeEventListener: vi.fn(), dispatchEvent: vi.fn(),
  })))
  vi.stubGlobal("IntersectionObserver", class {
    constructor(callback: (entries: Partial<IntersectionObserverEntry>[]) => void) { observed = callback }
    observe(element: Element) { target = element }
    unobserve() {}
    disconnect() {}
  })
})

afterEach(() => {
  observed = null
  target = null
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
})

describe("AnimatedSlidePreview HTML blocks", () => {
  it("runs a block over its box while the slide is on screen and stops it off screen", async () => {
    const { container } = renderWithIntl(
      <AnimatedSlidePreview defsUrl="/defs.json" composeUrl="/compose.json" slug="gauge" blockUrls={[BLOCK_URL]} />,
    )
    show(true)
    await waitFor(() => expect(container.querySelector("iframe[data-html-block]")).not.toBeNull())
    const frame = container.querySelector("iframe[data-html-block]") as HTMLIFrameElement
    expect(frame.getAttribute("src")).toBe(BLOCK_URL)
    expect(frame.getAttribute("sandbox")).toBe("allow-scripts")
    expect(frame.style.left).toBe("25%")

    show(false)
    expect(container.querySelector("iframe[data-html-block]")).toBeNull()
    show(true)
    expect(container.querySelector("iframe[data-html-block]")).not.toBeNull()
  })

  it("shows only the SVG without the block documents", async () => {
    const { container } = renderWithIntl(
      <AnimatedSlidePreview defsUrl="/defs.json" composeUrl="/compose.json" slug="gauge" />,
    )
    show(true)
    await waitFor(() => expect(container.querySelector("svg")).not.toBeNull())
    expect(container.querySelector("iframe")).toBeNull()
  })
})
