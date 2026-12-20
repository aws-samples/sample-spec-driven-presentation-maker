// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * The deck page's player: the surface's HtmlDeckFrame in a box of the deck's aspect ratio,
 * with the speaker view's button below. The frame itself is tested in
 * src/deck-surface/slides/HtmlDeckFrame.test.tsx, the speaker view in useSpeakerWindow.test.tsx.
 */

import { afterEach, describe, expect, it, vi } from "vitest"
import { fireEvent, screen } from "@testing-library/react"
import { renderWithIntl } from "@/test/renderWithIntl"
import { HtmlDeckPlayer } from "./HtmlDeckPlayer"
import { SPEAKER_WINDOW } from "./useSpeakerWindow"

const URL_1 = "https://bucket.s3.ap-northeast-1.amazonaws.com/html/d1/abc.html?X-Amz-Signature=1"

describe("HtmlDeckPlayer", () => {
  afterEach(() => { vi.restoreAllMocks() })

  it("plays the deck in the player's sandbox, at the requested slide", () => {
    renderWithIntl(<HtmlDeckPlayer htmlUrl={URL_1} deckName="Launch" slide={{ index: 2, seq: 1 }} />)
    const frame = screen.getByTitle("HTML deck: Launch")
    expect(frame.getAttribute("sandbox")).toBe("allow-scripts allow-popups allow-popups-to-escape-sandbox")
    expect(frame.getAttribute("src")).toBe(`${URL_1}#/2`)
  })

  it("follows the deck aspect ratio", () => {
    renderWithIntl(<HtmlDeckPlayer htmlUrl={URL_1} slideSize={{ width: 1280, height: 960 }} />)
    const wrapper = screen.getByTitle("HTML deck").parentElement as HTMLElement
    expect(wrapper.style.aspectRatio.replace(/\s+/g, "")).toBe("1280/960")
  })

  it("opens the speaker view from its button and from S", () => {
    const open = vi.spyOn(window, "open").mockReturnValue(null)
    renderWithIntl(<HtmlDeckPlayer htmlUrl={URL_1} />)
    fireEvent.click(screen.getByRole("button", { name: "Speaker view" }))
    fireEvent.keyDown(window, { key: "S" })
    expect(open).toHaveBeenCalledTimes(2)
    expect(open).toHaveBeenCalledWith("", SPEAKER_WINDOW, "popup,width=1100,height=720")
  })
})
