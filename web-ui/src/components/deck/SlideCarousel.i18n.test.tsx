// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0

import { describe, expect, it, vi } from "vitest"
import { cleanup, screen } from "@testing-library/react"
import { useMemo, useRef } from "react"
import { renderWithIntl } from "@/test/renderWithIntl"
import type { ChatPanelHandle } from "@/components/chat/ChatPanel"
import type { DeckDetail } from "@/services/deckService"

// The Folder button only renders in Local mode.
vi.mock("@/lib/mode", () => ({ IS_LOCAL: true }))

import { SlideCarousel } from "./SlideCarousel"
import { snapshotOf, useDeckSurfacePorts } from "./useDeckSurfacePorts"

const deck = (count: number): DeckDetail => ({
  deckId: "d1", name: "Deck", slideOrder: [], pptxUrl: "/out.pptx", updatedAt: "",
  specs: { brief: null, artDirection: null, outline: "- [s0] The first claim\n" },
  slides: Array.from({ length: count }, (_, i) => ({ slug: `s${i}`, previewUrl: `/api/decks/d1/preview/s${i}.png`, composeUrl: null, updatedAt: "" })),
})

function Page({ count }: { count: number }) {
  const chatRef = useRef<ChatPanelHandle>(null)
  const d = useMemo(() => deck(count), [count])
  const { ports } = useDeckSurfacePorts({ deckId: "d1", canChat: true, isMobile: false, idToken: "", chatRef, deck: d })
  const snapshot = useMemo(() => snapshotOf(d, "alice"), [d])
  return <SlideCarousel snapshot={snapshot} ports={ports} deckId="d1" deckName="Deck" workflowPhase="slides" specs={d.specs} />
}
const renderHeader = (locale: "en" | "ja", count = 7) => renderWithIntl(<Page count={count} />, { locale })

describe("SlideCarousel — words", () => {
  it("translates the slide count, owner, operations and the stage in Japanese", () => {
    renderHeader("ja")
    expect(screen.getAllByText("スライド 7 枚")).toHaveLength(2) // the header and the thumbnails' heading
    expect(screen.getByText("· 作成者: alice")).toBeTruthy()
    expect(screen.getByRole("button", { name: "フォルダを開く" }).textContent).toBe("フォルダ")
    expect(screen.getByRole("button", { name: "PPTX を開く" })).toBeTruthy()
    expect(screen.getByRole("button", { name: "スライド 1: The first claim" })).toBeTruthy()
    expect(screen.getByRole("button", { name: "次のスライド" })).toBeTruthy()
    expect(screen.getByText("1 / 7")).toBeTruthy()
    expect(screen.queryByText(/slides?\b/)).toBeNull()
  })

  it("keeps the English plural forms", () => {
    renderHeader("en", 1)
    expect(screen.getAllByText("1 slide")).toHaveLength(2)
    cleanup()
    renderHeader("en")
    expect(screen.getAllByText("7 slides")).toHaveLength(2)
    expect(screen.getByText("· by alice")).toBeTruthy()
    expect(screen.getByRole("button", { name: "Open folder" }).textContent).toBe("Folder")
  })
})
