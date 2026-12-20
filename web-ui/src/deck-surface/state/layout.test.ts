// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0

import { afterEach, describe, expect, it, vi } from "vitest"
import { act, renderHook } from "@testing-library/react"
import { layoutOf, useSurfaceLayout, WIDE_MIN_PX } from "./layout"

describe("the surface's layout", () => {
  afterEach(() => { vi.unstubAllGlobals() })

  it("is wide from 1024 px of the root", () => {
    expect(WIDE_MIN_PX).toBe(1024)
    expect(layoutOf(1023.5)).toBe("compact")
    expect(layoutOf(1024)).toBe("wide")
  })

  it("follows the root as it is resized", () => {
    let resized: ResizeObserverCallback = () => {}
    vi.stubGlobal("ResizeObserver", class {
      constructor(callback: ResizeObserverCallback) { resized = callback }
      observe() {}
      disconnect() {}
    })
    const root = document.createElement("div")
    root.getBoundingClientRect = () => ({ width: 1200 }) as DOMRect
    const ref = { current: root }
    const { result } = renderHook(() => useSurfaceLayout(ref))
    expect(result.current).toBe("wide")
    act(() => resized([{ contentRect: { width: 800 } } as ResizeObserverEntry], {} as ResizeObserver))
    expect(result.current).toBe("compact")
  })
})
