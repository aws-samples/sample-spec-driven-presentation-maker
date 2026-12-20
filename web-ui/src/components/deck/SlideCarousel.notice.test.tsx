// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * The deck surface's notice on the deck page: SlideCarousel holds it (its root stands in for
 * the surface's root), and the comment tool's provider, which sits above the carousel with
 * the chat, reaches it through the handle.
 */

import { beforeEach, describe, expect, it, vi } from "vitest"
import { act, fireEvent, screen } from "@testing-library/react"
import { createRef } from "react"
import { renderWithIntl } from "@/test/renderWithIntl"

vi.mock("@/hooks/usePreferences", () => ({ usePreferences: () => ({ viewMode: "full", setViewMode: vi.fn() }) }))

import { ReviewProvider, unseenNotify, useReview, type NoticeHandle, type Notify, type ReviewContextValue } from "@/deck-surface"
import { SlideCarousel } from "./SlideCarousel"

let api: ReviewContextValue
const setApi = (value: ReviewContextValue | null) => { api = value as ReviewContextValue }
function Capture() {
  setApi(useReview())
  return null
}

const slides = ["intro", "sales"].map((slug) => ({ slideId: slug, slug, previewUrl: `https://bucket.s3.amazonaws.com/d1/${slug}.png`, updatedAt: "" }))

function renderPage() {
  const handle = createRef<NoticeHandle>()
  const notify: Notify = (notice) => (handle.current?.notify ?? unseenNotify)(notice)
  const view = renderWithIntl(
    <ReviewProvider deckId="d1" slugs={["intro", "sales"]} enabled agentBusy={false} createRequest={vi.fn()} notify={notify}>
      <Capture />
      <div data-testid="preview" className="h-full">
        <SlideCarousel slides={slides} deckId="d1" deckName="Deck" workflowPhase="slides" noticeRef={handle} />
      </div>
    </ReviewProvider>,
  )
  return { ...view, handle }
}

describe("SlideCarousel holds the deck surface's notice", () => {
  beforeEach(() => { localStorage.clear() })

  it("adds nothing to the preview until there is a notice", () => {
    renderPage()
    expect(document.querySelector("[data-surface-notices]")).toBeNull()
    expect(document.querySelector(".surface-notice-anchor")).toBeNull()
  })

  it("a deleted comment's Undo is a button in the preview, and it puts the comment back", () => {
    renderPage()
    act(() => { api.addFrame("intro", [10, 10, 200, 100]) })
    act(() => { api.setEditorText("bigger"); api.closeEditor(true) })
    act(() => { api.deleteFrame("A") })
    const notice = document.querySelector<HTMLElement>("[data-surface-notice]")!
    expect(notice.textContent).toContain("Deleted A")
    expect(screen.getByTestId("preview").contains(notice)).toBe(true)
    // The last thing in the carousel's root: it lies on the root's bottom edge.
    expect(screen.getByTestId("preview").firstElementChild!.lastElementChild).toBe(notice.closest(".surface-notice-anchor"))
    fireEvent.click(screen.getByRole("button", { name: "Undo" }))
    expect(api.drafts.map((d) => [d.name, d.text])).toEqual([["A", "bigger"]])
    expect(document.querySelector("[data-surface-notice]")).toBeNull()
  })

  it("the notice stays through a change of tab", () => {
    renderPage()
    act(() => { api.addFrame("intro", [10, 10, 200, 100]) })
    act(() => { api.closeEditor(true) })
    act(() => { api.deleteFrame("A") })
    fireEvent.click(screen.getAllByRole("tab")[0])
    expect(document.querySelector("[data-surface-notice]")).not.toBeNull()
    expect(api.canUndo).toBe(true)
  })
})
