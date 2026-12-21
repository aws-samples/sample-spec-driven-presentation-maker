// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0

import { describe, expect, it } from "vitest"
import { renderWithIntl } from "@/test/renderWithIntl"
import { BlockFrames } from "./BlockFrames"

describe("BlockFrames", () => {
  it("runs each block in its own frame with scripts and nothing else, over its box", () => {
    const { container } = renderWithIntl(<BlockFrames slug="intro" blocks={[
      { x: 0.1, y: 0.2, width: 0.3, height: 0.4, src: "https://x/b0.html" },
      { x: 0, y: 0, width: 1, height: 1, srcDoc: "<p>b1</p>" },
    ]} />)
    const frames = [...container.querySelectorAll("iframe")]
    expect(frames.map((f) => f.getAttribute("sandbox"))).toEqual(["allow-scripts", "allow-scripts"])
    expect(frames[0].getAttribute("src")).toBe("https://x/b0.html")
    expect(frames[1].getAttribute("srcdoc")).toBe("<p>b1</p>")
    expect(frames.map((f) => f.title)).toEqual(["HTML block 1", "HTML block 2"])
    const box = frames[0].parentElement as HTMLElement
    expect([box.style.left, box.style.top, box.style.width, box.style.height]).toEqual(["10%", "20%", "30%", "40%"])
    expect([...container.querySelectorAll<HTMLElement>("[data-surface='frame']")].map((f) => f.dataset.name)).toEqual(["intro/1", "intro/2"])
  })
})
