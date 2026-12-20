// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/** The surface's root in Japanese: the tabs, the Slides count, the loading and failure words. */

import { describe, expect, it } from "vitest"
import { screen } from "@testing-library/react"
import { renderWithIntl } from "@/test/renderWithIntl"
import { deckSnapshot } from "@/test/deckSnapshot"
import { memoryPorts } from "@/deck-surface/testing/memoryPorts"
import { DeckSurface } from "./DeckSurface"

const ports = () => memoryPorts.webui().ports

describe("DeckSurface in Japanese", () => {
  it("names the tabs, marks the written specs and counts the slides", () => {
    const deck = deckSnapshot({ one: "1", two: null, three: "1" }, { brief: "# B", outline: "- [one] A" })
    renderWithIntl(<DeckSurface read={{ status: "ready", deck }} ports={ports()} placement={{ height: "fill" }} />, { locale: "ja" })
    expect(screen.getByRole("tablist", { name: "デッキの工程" })).toBeTruthy()
    expect(screen.getAllByRole("tab").map((tab) => tab.getAttribute("aria-label"))).toEqual([
      "ブリーフ: 作成済み", "アートディレクション", "アウトライン: 作成済み", "スライド（スライド 3 枚中 2 枚）",
    ])
    expect(screen.getAllByRole("tab")[3].textContent).toBe("スライド2/3")
  })

  it("says it is loading, and that the deck could not be read with Reload", () => {
    const view = renderWithIntl(<DeckSurface read={{ status: "loading" }} ports={ports()} placement={{ height: "fill" }} />, { locale: "ja" })
    expect(screen.getByText("デッキを読み込み中")).toBeTruthy()
    view.rerender(<DeckSurface read={{ status: "failed", message: "HTTP 404", retry: () => {} }} ports={ports()} placement={{ height: "fill" }} />)
    expect(screen.getByText("デッキを読み込めませんでした")).toBeTruthy()
    expect(screen.getByRole("button", { name: "再読み込み" })).toBeTruthy()
  })

  it("says there is nothing yet on a new deck", () => {
    renderWithIntl(<DeckSurface read={{ status: "empty" }} ports={ports()} placement={{ height: "fill" }} />, { locale: "ja" })
    expect(screen.getByText("ブリーフはまだありません")).toBeTruthy()
  })

  it("names the owner and the operations", () => {
    const deck = deckSnapshot({ one: "1" }, { owner: "alice" })
    renderWithIntl(<DeckSurface read={{ status: "ready", deck }} ports={ports()} placement={{ height: "fill" }} />, { locale: "ja" })
    expect(screen.getByText("作成者: alice")).toBeTruthy()
    expect(screen.getByRole("button", { name: "フォルダを開く" })).toBeTruthy()
    expect(screen.getByRole("button", { name: "スライド 1: one" })).toBeTruthy()
  })
})
