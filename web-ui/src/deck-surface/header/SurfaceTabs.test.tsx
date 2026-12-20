// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0

import { describe, expect, it, vi } from "vitest"
import { act, fireEvent, screen } from "@testing-library/react"
import { useState, type ComponentProps } from "react"
import { renderWithIntl } from "@/test/renderWithIntl"
import type { SurfaceTab } from "@/deck-surface/ports"
import { SurfaceTabs } from "./SurfaceTabs"

type Props = ComponentProps<typeof SurfaceTabs>

const BASE: Props = {
  idBase: "s",
  tab: "brief",
  onPick: () => {},
  disabled: false,
  written: { brief: false, artDirection: false, outline: false },
  slides: { done: 0, total: 0 },
  held: [],
}

function Tabs(props: Partial<Props>) {
  const [tab, setTab] = useState<SurfaceTab | null>(props.tab === undefined ? BASE.tab : props.tab)
  return <SurfaceTabs {...BASE} {...props} tab={tab} onPick={(next) => { setTab(next); props.onPick?.(next) }} />
}

const tabs = () => screen.getAllByRole("tab")
const tab = (name: string) => tabs().find((element) => element.dataset.tab === name)!

describe("the surface's tabs", () => {
  it("are the four steps in order, each naming its panel", () => {
    renderWithIntl(<Tabs />)
    expect(screen.getByRole("tablist", { name: "Deck steps" })).toBeTruthy()
    expect(tabs().map((element) => element.dataset.tab)).toEqual(["brief", "artDirection", "outline", "slides"])
    expect(tabs().map((element) => element.getAttribute("aria-controls"))).toEqual(["s-panel-brief", "s-panel-artDirection", "s-panel-outline", "s-panel-slides"])
    expect(tabs().map((element) => element.textContent)).toEqual(["Brief", "Art direction", "Outline", "Slides"])
    expect(tabs().map((element) => element.getAttribute("data-surface"))).toEqual(["tab", "tab", "tab", "tab"])
  })

  it("the current tab alone takes the focus; arrows, Home and End move and select", () => {
    const onPick = vi.fn()
    renderWithIntl(<Tabs onPick={onPick} />)
    expect(tabs().map((element) => element.tabIndex)).toEqual([0, -1, -1, -1])
    act(() => { tab("brief").focus() })
    fireEvent.keyDown(tab("brief"), { key: "ArrowRight" })
    expect(tab("artDirection").getAttribute("aria-selected")).toBe("true")
    expect(document.activeElement).toBe(tab("artDirection"))
    fireEvent.keyDown(tab("artDirection"), { key: "End" })
    expect(document.activeElement).toBe(tab("slides"))
    fireEvent.keyDown(tab("slides"), { key: "ArrowRight" })
    expect(document.activeElement).toBe(tab("brief"))
    fireEvent.keyDown(tab("brief"), { key: "ArrowLeft" })
    expect(document.activeElement).toBe(tab("slides"))
    fireEvent.keyDown(tab("slides"), { key: "Home" })
    expect(onPick.mock.calls.map(([t]) => t)).toEqual(["artDirection", "slides", "brief", "slides", "brief"])
    expect(tabs().map((element) => element.tabIndex)).toEqual([0, -1, -1, -1])
  })

  it("marks a written spec with a check, in its name too", () => {
    renderWithIntl(<Tabs written={{ brief: true, artDirection: false, outline: true }} />)
    expect(tab("brief").querySelector("[data-mark='done']")).toBeTruthy()
    expect(tab("artDirection").querySelector("[data-mark='done']")).toBeNull()
    expect(screen.getByRole("tab", { name: "Outline: written" })).toBe(tab("outline"))
  })

  it("counts the slides: done/total while some have no preview, the number once all have, nothing without slides", () => {
    const view = renderWithIntl(<Tabs slides={{ done: 3, total: 7 }} />)
    expect(tab("slides").textContent).toBe("Slides3/7")
    expect(tab("slides").getAttribute("aria-label")).toBe("Slides, 3 of 7 slides")
    view.rerender(<Tabs slides={{ done: 7, total: 7 }} />)
    expect(tab("slides").textContent).toBe("Slides7")
    expect(tab("slides").getAttribute("aria-label")).toBe("Slides 7")
    view.rerender(<Tabs slides={{ done: 0, total: 0 }} />)
    expect(tab("slides").textContent).toBe("Slides")
  })

  it("puts a dot on a held tab and says so in its name", () => {
    renderWithIntl(<Tabs held={["slides"]} />)
    expect(tab("slides").querySelector("[data-mark='held']")).toBeTruthy()
    expect(tab("slides").getAttribute("aria-label")).toBe("Slides: changed while you were editing")
    expect(tab("outline").querySelector("[data-mark='held']")).toBeNull()
  })

  it("are drawn but not pressable while disabled, and none is selected without a tab", () => {
    const onPick = vi.fn()
    renderWithIntl(<SurfaceTabs {...BASE} tab={null} disabled onPick={onPick} />)
    expect(tabs().every((element) => element.getAttribute("aria-disabled") === "true")).toBe(true)
    expect(tabs().some((element) => element.getAttribute("aria-selected") === "true")).toBe(false)
    expect(tab("brief").tabIndex).toBe(0)
    fireEvent.click(tab("outline"))
    fireEvent.keyDown(tab("brief"), { key: "ArrowRight" })
    expect(onPick).not.toHaveBeenCalled()
  })

  it("are each a target of 24 px at least, words or not", () => {
    renderWithIntl(<Tabs />)
    for (const element of tabs()) expect(element.className.split(/\s+/)).toEqual(expect.arrayContaining(["min-h-6", "min-w-6"]))
  })

  it("in Japanese", () => {
    renderWithIntl(<Tabs written={{ brief: true, artDirection: false, outline: false }} slides={{ done: 2, total: 5 }} held={["outline"]} />, { locale: "ja" })
    expect(screen.getByRole("tablist", { name: "デッキの工程" })).toBeTruthy()
    expect(tabs().map((element) => element.getAttribute("aria-label"))).toEqual([
      "ブリーフ: 作成済み", "アートディレクション", "アウトライン: 編集中に更新あり", "スライド（スライド 5 枚中 2 枚）",
    ])
  })
})
