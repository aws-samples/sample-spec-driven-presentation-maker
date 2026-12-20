// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * The outline on the deck page: its store sits at SlideCarousel's root, so edits stay while
 * the reader switches tabs and nothing is saved until they are sent; sending saves through the
 * API, then passes the message to the chat panel.
 */

import { beforeEach, describe, expect, it, vi } from "vitest"
import { act, fireEvent, screen } from "@testing-library/react"
import type { RefObject } from "react"
import { renderWithIntl } from "@/test/renderWithIntl"
import type { ChatPanelHandle } from "@/components/chat/ChatPanel"

vi.mock("@/lib/mode", () => ({ IS_LOCAL: false }))
vi.mock("@/hooks/usePreferences", () => ({
  usePreferences: () => ({ viewMode: "grid", setViewMode: () => {}, sendWithEnter: true, setSendWithEnter: () => {} }),
}))
const { putOutline } = vi.hoisted(() => ({ putOutline: vi.fn() }))
vi.mock("@/services/deckService", async (orig) => ({
  ...(await orig<typeof import("@/services/deckService")>()),
  putOutline,
}))

import { SlideCarousel } from "./SlideCarousel"
import { useDeckSurfacePorts } from "./useDeckSurfacePorts"

const OUTLINE = ["# Deck", "", "## Opening", "", "- [one] First claim", "", "- [two] Second claim", ""].join("\n")
const specs = { brief: "# Brief\n\nWhat the deck is for.\n", outline: OUTLINE, artDirection: null }

const chatSend = vi.fn<ChatPanelHandle["sendMessage"]>()
const chatRef: RefObject<ChatPanelHandle | null> = { current: { insertAtCursor: vi.fn(), sendMessage: chatSend, focus: vi.fn() } }

function Page() {
  const ports = useDeckSurfacePorts({ deckId: "d1", canChat: true, isMobile: false, idToken: "tok", chatRef })
  return <SlideCarousel slides={[]} deckId="d1" deckName="Deck" specs={specs} ports={ports} agentBusy={false} />
}

const tab = (name: string) => screen.getByRole("tab", { name: new RegExp(name) })
const firstRow = () => document.querySelector<HTMLElement>("[data-surface='outline-row'][data-slug='one']")!
const flush = () => act(async () => { for (let i = 0; i < 10; i++) await Promise.resolve() })

describe("SlideCarousel — the outline", () => {
  beforeEach(() => {
    vi.clearAllMocks()
    putOutline.mockResolvedValue(undefined)
    chatSend.mockResolvedValue(true)
  })

  it("keeps an unsent edit while the reader switches tabs, and saves nothing until it is sent", () => {
    renderWithIntl(<Page />)
    fireEvent.click(tab("Outline"))
    fireEvent.doubleClick(firstRow().querySelector("[data-row-button]")!)
    const field = firstRow().querySelector<HTMLTextAreaElement>("textarea[name='outline-claim']")!
    fireEvent.change(field, { target: { value: "Edited claim" } })
    fireEvent.keyDown(field, { key: "Enter" })
    expect(screen.getByText("2 unsent changed lines")).toBeTruthy()

    fireEvent.click(tab("Brief"))
    expect(document.querySelector("[data-surface='outline-row']")).toBeNull()
    fireEvent.click(tab("Outline"))
    expect(firstRow().querySelector("[data-row-button]")!.textContent).toContain("Edited claim")
    expect(screen.getByText("2 unsent changed lines")).toBeTruthy()
    expect(putOutline).not.toHaveBeenCalled()
  })

  it("sending saves the outline through the API, then passes the message to the chat once", async () => {
    renderWithIntl(<Page />)
    fireEvent.click(tab("Outline"))
    fireEvent.click(screen.getByRole("button", { name: "Delete chapter 1" }))
    fireEvent.click(screen.getByRole("button", { name: /Send changes/ }))
    await flush()
    expect(putOutline).toHaveBeenCalledTimes(1)
    expect(putOutline).toHaveBeenCalledWith("d1", OUTLINE.replace("## Opening\n", ""), "tok")
    expect(chatSend).toHaveBeenCalledTimes(1)
    expect(putOutline.mock.invocationCallOrder[0]).toBeLessThan(chatSend.mock.invocationCallOrder[0])
    const [, options] = chatSend.mock.calls[0]
    expect(options?.displayContent).toContain("Edited and sent outline")
    expect(screen.queryByText(/unsent changed line/)).toBeNull()
    expect(screen.getByText("Changes sent").closest("[data-surface-notice]")).not.toBeNull()
  })

  it("grid thumbnails carry their chapter's colour from the saved outline; a slide before the first chapter has none", () => {
    const slugs = ["intro", "c1", "c2", "c3", "c4", "c5", "c6", "c7"]
    const outline = [
      "# Deck", "", "- [intro] Before any chapter", "",
      ...slugs.slice(1).flatMap((slug, i) => [`## Chapter ${i + 1}`, "", `- [${slug}] Claim ${i + 1}`, ""]),
    ].join("\n")
    const slides = slugs.map((slug) => ({ slug, previewUrl: `https://example.test/${slug}.png`, updatedAt: "2026-12-20T00:00:00Z" }))
    renderWithIntl(<SlideCarousel slides={slides} deckId="d1" deckName="Deck" specs={{ ...specs, outline }} />)
    fireEvent.click(tab("Slides"))
    const thumbnail = (slug: string) => document.querySelector(`[data-slide-id='${slug}']`)
    const band = (slug: string) => thumbnail(slug)?.querySelector("[data-surface='chapter-band']")?.className.match(/bg-chapter-\d/)?.[0] ?? null
    expect(thumbnail("intro")).not.toBeNull()
    expect(band("intro")).toBeNull()
    expect(band("c1")).toBe("bg-chapter-1")
    expect(band("c2")).toBe("bg-chapter-2")
    expect(band("c7")).toBe("bg-chapter-1")
  })
})
