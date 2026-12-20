// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0

import { describe, expect, it, vi } from "vitest"
import { renderHook, screen, waitFor } from "@testing-library/react"
import { renderWithIntl } from "@/test/renderWithIntl"
import { PORT_SETS } from "@/deck-surface/testing/memoryPorts"
import type { SlideStamp } from "@/deck-surface/ports"
import { Thumbnails } from "./Thumbnails"
import { slideTitles } from "./titles"
import { useSlideContents } from "./useSlideContents"

const slides: SlideStamp[] = [
  { slug: "a", built: null, stamp: "1" },
  { slug: "b", built: null, stamp: "2" },
  { slug: "c", built: false, stamp: null },
]

describe.each(PORT_SETS)("Thumbnails ($name ports)", ({ make }) => {
  function mount(comments = new Map<string, number>(), chapters = new Map<string, number>()) {
    const m = make()
    m.slides.set("a", { kind: "image", stamp: "1", src: "https://x/a.png" })
    const contents = renderHook(() => useSlideContents(m.ports.loadSlide, true)).result
    const view = renderWithIntl(
      <Thumbnails
        slides={slides} titles={slideTitles("- [a] Alpha\n", slides.map((s) => s.slug))} current="a"
        contents={contents.current} drawn={new Map([["a", "1"], ["b", "1"]])} comments={comments}
        chapters={chapters} slideSize={{ width: 1920, height: 1080 }} onPick={vi.fn()}
      />,
    )
    return { m, view, contents }
  }

  it("counts the slides and names each one by its number and title", () => {
    mount()
    expect(screen.getByText("3 slides")).toBeTruthy()
    expect(screen.getByRole("button", { name: "Slide 1: Alpha" }).getAttribute("aria-current")).toBe("true")
    expect(screen.getByRole("button", { name: "Slide 2: b" })).toBeTruthy()
  })

  it("reads the pictures of the slides in view, one at a time; a slide without a preview is not read", async () => {
    const { m } = mount()
    await waitFor(() => expect(m.calls.filter((c) => c.port === "loadSlide").map((c) => c.args)).toEqual([["a", "1"], ["b", "2"]]))
  })

  it("marks the comments not sent, a slide not made and one made again since it was on the stage", () => {
    mount(new Map([["a", 2]]))
    expect(screen.getByLabelText("2 comments").textContent).toBe("2")
    expect(screen.getByRole("img", { name: "Not built yet" })).toBeTruthy()
    const rebuilt = screen.getByRole("img", { name: "Rebuilt" })
    expect(rebuilt.closest("button")?.getAttribute("aria-label")).toBe("Slide 2: b")
    expect(rebuilt.closest("button")?.querySelector(".surface-thumb-enter")).not.toBeNull()
  })

  it("carries each slide's chapter colour as a band on its picture; a slide in no chapter has none", () => {
    mount(undefined, new Map([["a", 1], ["b", 7]]))
    const band = (name: string) => screen.getByRole("button", { name }).querySelector('[data-surface="chapter-band"]')
    expect(band("Slide 1: Alpha")?.className).toContain("bg-chapter-1")
    // Six colours round and round: chapter 7 has chapter 1's.
    expect(band("Slide 2: b")?.className).toContain("bg-chapter-1")
    expect(band("Slide 3: c")).toBeNull()
  })
})
