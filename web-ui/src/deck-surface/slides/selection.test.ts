// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0

import { describe, expect, it } from "vitest"
import type { SlideStamp } from "@/deck-surface/ports"
import { initialSlide, keptSlide } from "./selection"

const s = (slug: string, stamp: string | null = null): SlideStamp => ({ slug, built: null, stamp })

describe("initialSlide", () => {
  it("is the first slide with a stamp", () => {
    expect(initialSlide([s("a"), s("b", "1"), s("c", "2")])).toBe("b")
  })
  it("is the first slide when none has a stamp", () => {
    expect(initialSlide([s("a"), s("b")])).toBe("a")
  })
  it("is null without slides", () => {
    expect(initialSlide([])).toBeNull()
  })
})

describe("keptSlide", () => {
  const prev = [s("a"), s("b"), s("c")]
  it("keeps a slide that is still there", () => {
    expect(keptSlide(prev, [s("c"), s("a")], "a")).toBe("a")
  })
  it("takes the slide now at the place of one that went, or the last", () => {
    expect(keptSlide(prev, [s("a"), s("c")], "b")).toBe("c")
    expect(keptSlide(prev, [s("a"), s("b")], "c")).toBe("b")
  })
  it("is null when the deck has no slides left", () => {
    expect(keptSlide(prev, [], "a")).toBeNull()
  })
})
