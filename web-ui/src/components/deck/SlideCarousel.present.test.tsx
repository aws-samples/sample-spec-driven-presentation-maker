// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * HTML decks on the AWS stack: Present opens the signed-in Present page (no presigned URL
 * leaves the app); PDF opens the print view from a 15-minute `print` URL.
 */

import { afterEach, describe, expect, it, vi } from "vitest"
import { fireEvent, screen } from "@testing-library/react"
import { renderWithIntl } from "@/test/renderWithIntl"
import type { SlidePreview } from "@/services/deckService"

vi.mock("@/lib/mode", () => ({ IS_LOCAL: false }))
const { fetchHtmlUrl } = vi.hoisted(() => ({ fetchHtmlUrl: vi.fn() }))
vi.mock("@/services/deckService", async (orig) => ({
  ...(await orig<typeof import("@/services/deckService")>()),
  fetchHtmlUrl,
}))

import { SlideCarousel } from "./SlideCarousel"

const HTML_URL = "https://bucket.s3.amazonaws.com/html/d1/abc.html?X-Amz-Signature=x"
const slides = [{ slug: "cover", previewUrl: null, composeUrl: null, updatedAt: "2026-12-15T00:00:00Z" }] as unknown as SlidePreview[]

function renderCarousel() {
  return renderWithIntl(
    <SlideCarousel slides={slides} deckId="d1" deckName="Deck" outputFormat="html" htmlUrl={HTML_URL}
      slideSize={{ width: 1920, height: 1080 }} workflowPhase="slides" idToken="tok" />,
  )
}

describe("SlideCarousel — Present and PDF on the AWS stack", () => {
  afterEach(() => { vi.restoreAllMocks(); fetchHtmlUrl.mockReset() })

  it("Present opens the Present page, and asks for no URL", () => {
    const open = vi.spyOn(window, "open").mockReturnValue(null)
    renderCarousel()
    fireEvent.click(screen.getByRole("button", { name: "Present in a new tab" }))
    expect(open).toHaveBeenCalledWith("/decks/present/#d1", "_blank", "noopener")
    expect(fetchHtmlUrl).not.toHaveBeenCalled()
    expect(JSON.stringify(open.mock.calls)).not.toContain("X-Amz")
  })

  it("PDF opens the print view of a print URL", async () => {
    const tab = { opener: {} as unknown, location: { replace: vi.fn() }, close: vi.fn() }
    vi.spyOn(window, "open").mockReturnValue(tab as unknown as Window)
    fetchHtmlUrl.mockResolvedValue({ url: HTML_URL, expiresIn: 900 })
    renderCarousel()
    fireEvent.click(screen.getByRole("button", { name: /PDF/ }))
    await vi.waitFor(() => expect(tab.location.replace).toHaveBeenCalledWith(`${HTML_URL}#print-pdf`))
    expect(fetchHtmlUrl).toHaveBeenCalledWith("d1", "print", "tok")
    expect(tab.opener).toBeNull()
  })
})
