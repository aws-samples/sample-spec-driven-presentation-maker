// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * HTML decks on the AWS stack, through the deck page's own ports (`useDeckSurfacePorts`) and the
 * deck surface (`DeckSurface`):
 * Present opens the signed-in Present page (no presigned URL leaves the app); PDF opens the
 * print view from a 15-minute `print` URL; a failure is the surface's notice with Retry.
 */

import { afterEach, describe, expect, it, vi } from "vitest"
import { fireEvent, screen } from "@testing-library/react"
import { useMemo, useRef } from "react"
import { renderWithIntl } from "@/test/renderWithIntl"
import type { ChatPanelHandle } from "@/components/chat/ChatPanel"
import type { DeckDetail } from "@/services/deckService"

vi.mock("@/lib/mode", () => ({ IS_LOCAL: false }))
const { fetchHtmlUrl } = vi.hoisted(() => ({ fetchHtmlUrl: vi.fn() }))
vi.mock("@/services/deckService", async (orig) => ({
  ...(await orig<typeof import("@/services/deckService")>()),
  fetchHtmlUrl,
}))

import { DeckSurface, type DeckRead } from "@/deck-surface"
import { snapshotOf, useDeckSurfacePorts } from "./useDeckSurfacePorts"

const HTML_URL = "https://bucket.s3.amazonaws.com/html/d1/abc.html?X-Amz-Signature=x"
const DECK: DeckDetail = {
  deckId: "d1", name: "Deck", slideOrder: ["cover"], pptxUrl: null, updatedAt: "", outputFormat: "html", htmlUrl: HTML_URL,
  slideSize: { width: 1920, height: 1080 },
  slides: [{ slug: "cover", previewUrl: null, composeUrl: null, updatedAt: "2026-12-15T00:00:00Z" }],
}

function Page() {
  const chatRef = useRef<ChatPanelHandle>(null)
  const { ports } = useDeckSurfacePorts({ deckId: "d1", canChat: true, isMobile: false, idToken: "tok", chatRef, deck: DECK })
  const read = useMemo<DeckRead>(() => ({ status: "ready", deck: snapshotOf(DECK, null) }), [])
  return <DeckSurface read={read} ports={ports} placement={{ height: "fill" }} agent={{ busy: false, phase: "slides" }} />
}

describe("DeckSurface on the deck page — Present and PDF on the AWS stack", () => {
  afterEach(() => { vi.restoreAllMocks(); fetchHtmlUrl.mockReset() })

  it("Present opens the Present page, and asks for no URL", () => {
    const open = vi.spyOn(window, "open").mockReturnValue(null)
    renderWithIntl(<Page />)
    fireEvent.click(screen.getByRole("button", { name: "Present in a new tab" }))
    expect(open).toHaveBeenCalledWith("/present/#d1", "_blank", "noopener")
    expect(fetchHtmlUrl).not.toHaveBeenCalled()
    expect(JSON.stringify(open.mock.calls)).not.toContain("X-Amz")
  })

  it("PDF opens the print view of a print URL", async () => {
    const tab = { opener: {} as unknown, location: { replace: vi.fn() }, close: vi.fn() }
    vi.spyOn(window, "open").mockReturnValue(tab as unknown as Window)
    fetchHtmlUrl.mockResolvedValue({ url: HTML_URL, expiresIn: 900 })
    renderWithIntl(<Page />)
    fireEvent.click(screen.getByRole("button", { name: /PDF/ }))
    await vi.waitFor(() => expect(tab.location.replace).toHaveBeenCalledWith(`${HTML_URL}#print-pdf`))
    expect(fetchHtmlUrl).toHaveBeenCalledWith("d1", "print", "tok")
    expect(tab.opener).toBeNull()
  })

  it("a PDF that cannot open is the surface's notice, and Retry asks again", async () => {
    const tab = { opener: {} as unknown, location: { replace: vi.fn() }, close: vi.fn() }
    vi.spyOn(window, "open").mockReturnValue(tab as unknown as Window)
    vi.spyOn(console, "error").mockImplementation(() => {})
    fetchHtmlUrl.mockRejectedValueOnce(new Error("Failed to get HTML URL: 403")).mockResolvedValue({ url: HTML_URL, expiresIn: 900 })
    renderWithIntl(<Page />)
    fireEvent.click(screen.getByRole("button", { name: /PDF/ }))
    await vi.waitFor(() => expect(document.querySelector("[data-surface='notice']")?.textContent).toContain("Couldn't open the PDF view"))
    expect(tab.close).toHaveBeenCalled()
    fireEvent.click(screen.getByRole("button", { name: "Retry" }))
    await vi.waitFor(() => expect(tab.location.replace).toHaveBeenCalledWith(`${HTML_URL}#print-pdf`))
  })

  it("the player and its speaker view's button are on the stage", () => {
    renderWithIntl(<Page />)
    // No slide has a preview yet: the deck opens on its brief.
    fireEvent.click(screen.getByRole("tab", { name: /Slides/ }))
    expect(document.querySelector('iframe[title="HTML deck: Deck"]')).not.toBeNull()
    expect(screen.getByRole("button", { name: "Speaker view" })).toBeTruthy()
  })
})
