// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0

import { describe, expect, it } from "vitest"
import { screen } from "@testing-library/react"
import { renderWithIntl } from "@/test/renderWithIntl"
import { HtmlBlockFrames, parseBlockBoxes } from "./HtmlBlockFrames"

const URL_A = "https://bucket.s3.ap-northeast-1.amazonaws.com/html/d1/block/gauge_200_0.html?X-Amz-Signature=1"
const URL_B = "https://bucket.s3.ap-northeast-1.amazonaws.com/html/d1/block/gauge_200_1.html?X-Amz-Signature=1"
const BOX = { x: 0.25, y: 0.1, width: 0.5, height: 0.4 }

describe("HtmlBlockFrames", () => {
  it("runs each block in its own scripts-only sandbox over its box", () => {
    renderWithIntl(<HtmlBlockFrames boxes={[BOX, { x: 0, y: 0.5, width: 1, height: 0.5 }]} urls={[URL_A, URL_B]} />)

    const first = screen.getByTitle("HTML block 1") as HTMLIFrameElement
    expect(first.getAttribute("sandbox")).toBe("allow-scripts")
    expect(first.getAttribute("referrerpolicy")).toBe("no-referrer")
    expect(first.classList).toContain("bg-white")  // a transparent block shows white, as in PowerPoint
    expect(first.getAttribute("src")).toBe(URL_A)
    expect([first.style.left, first.style.top, first.style.width, first.style.height]).toEqual(["25%", "10%", "50%", "40%"])
    expect(screen.getByTitle("HTML block 2").getAttribute("src")).toBe(URL_B)
  })

  it("keeps a running block across a re-signed URL and loads a new build", () => {
    const { rerender } = renderWithIntl(<HtmlBlockFrames boxes={[BOX]} urls={[URL_A]} />)
    rerender(<HtmlBlockFrames boxes={[BOX]} urls={[URL_A.replace("Signature=1", "Signature=2")]} />)
    expect(screen.getByTitle("HTML block 1").getAttribute("src")).toBe(URL_A)

    const next = URL_A.replace("gauge_200_0", "gauge_300_0")
    rerender(<HtmlBlockFrames boxes={[BOX]} urls={[next]} />)
    expect(screen.getByTitle("HTML block 1").getAttribute("src")).toBe(next)
  })

  it("runs nothing when the boxes and documents are not from one build, and skips a missing document", () => {
    const { container, rerender } = renderWithIntl(<HtmlBlockFrames boxes={[BOX]} urls={[URL_A, URL_B]} />)
    expect(container.querySelectorAll("iframe")).toHaveLength(0)
    rerender(<HtmlBlockFrames boxes={[BOX, BOX]} urls={[null, URL_B]} />)
    expect([...container.querySelectorAll("iframe")].map((f) => f.title)).toEqual(["HTML block 2"])
  })
})

describe("parseBlockBoxes", () => {
  it("takes a list of fractional boxes and refuses anything else whole", () => {
    expect(parseBlockBoxes([BOX])).toEqual([BOX])
    expect(parseBlockBoxes(undefined)).toEqual([])
    expect(parseBlockBoxes("x")).toEqual([])
    expect(parseBlockBoxes([BOX, { ...BOX, width: 2 }])).toEqual([])
    expect(parseBlockBoxes([BOX, { ...BOX, x: "0.1" }])).toEqual([])
    expect(parseBlockBoxes([null])).toEqual([])
  })
})
