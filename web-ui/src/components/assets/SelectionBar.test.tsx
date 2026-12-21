// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
import { describe, expect, it } from "vitest"
import { fireEvent, screen, within } from "@testing-library/react"
import { useState } from "react"

import { renderWithIntl } from "@/test/renderWithIntl"
import { testRules } from "@/test/assetRules"
import { importRow } from "@/test/importRows"
import { SelectionBar, type BarPop } from "./SelectionBar"
import type { ImportRow } from "./importRow"
import type { RulesPayload } from "@/services/assetService"

function Harness({ initial, rules = testRules() }: { initial: ImportRow[]; rules?: RulesPayload }) {
  const [rows, setRows] = useState(initial)
  const [pop, setPop] = useState<BarPop>(null)
  return (
    <>
      <SelectionBar
        rows={rows}
        taken={new Set(["office-2"])}
        pop={pop}
        onPop={setPop}
        rules={rules}
        pool={new Map()}
        kindWords={[{ value: "photo", words: ["photo", "写真"] }]}
        bgWords={[{ value: "dark", words: ["dark", "暗い背景"] }, { value: "light", words: ["light", "明るい背景"] }]}
        onUpdate={(change) => setRows((prev) => prev.map((r) => ({ ...r, ...change(r) })))}
        onRemove={() => {}}
        onClear={() => {}}
        onTagAdded={() => {}}
      />
      <output data-testid="rows">{JSON.stringify(rows.map((r) => [r.displayName, r.kind, r.background, r.ownTags]))}</output>
    </>
  )
}

const rows = () => JSON.parse(screen.getByTestId("rows").textContent!)
const six = () => Array.from({ length: 6 }, (_, i) => importRow(i + 1))

describe("SelectionBar", () => {
  it("shows the kind and the background as buttons that open a panel", () => {
    renderWithIntl(<Harness initial={six()} />, { locale: "ja" })
    const bar = screen.getByRole("toolbar")
    expect(within(bar).getAllByRole("button").map((b) => b.textContent || b.getAttribute("aria-label")))
      .toEqual(["名前", "種類", "背景", "タグ", "外す", "選択を解除"])
    expect(within(bar).queryByRole("button", { name: "写真" })).toBeNull()
    const kind = within(bar).getByRole("button", { name: "種類" })
    expect(kind.getAttribute("aria-expanded")).toBe("false")
    fireEvent.click(kind)
    expect(kind.getAttribute("aria-expanded")).toBe("true")
    expect(screen.getByRole("dialog", { name: "種類" })).toBeTruthy()
  })

  it("sets the kind on every selected file and clears it on a second press", () => {
    renderWithIntl(<Harness initial={six()} />, { locale: "ja" })
    expect(screen.getByText("6 件を選択")).toBeTruthy()
    fireEvent.click(screen.getByRole("button", { name: "種類" }))
    const photo = screen.getByRole("button", { name: "写真" })
    expect(document.activeElement).toBe(screen.getByRole("button", { name: "アイコン" }))
    fireEvent.click(photo)
    expect(rows().every((r: string[]) => r[1] === "photo")).toBe(true)
    expect(photo.getAttribute("aria-pressed")).toBe("true")
    fireEvent.click(photo)
    expect(rows().every((r: string[]) => r[1] === "")).toBe(true)
  })

  it("shows nothing pressed when the files differ, and pressing sets it on all", () => {
    renderWithIntl(<Harness initial={[importRow(1, { kind: "photo" }), importRow(2, { kind: "logo" })]} />, { locale: "ja" })
    fireEvent.click(screen.getByRole("button", { name: "種類" }))
    const panel = screen.getByRole("dialog", { name: "種類" })
    expect(within(panel).getAllByRole("button").every((b) => b.getAttribute("aria-pressed") === "false")).toBe(true)
    fireEvent.click(within(panel).getByRole("button", { name: "写真" }))
    expect(rows().map((r: string[]) => r[1])).toEqual(["photo", "photo"])
  })

  it("turns each background side on and off for all", () => {
    renderWithIntl(<Harness initial={[importRow(1, { background: "light" }), importRow(2)]} />, { locale: "ja" })
    fireEvent.click(screen.getByRole("button", { name: "背景" }))
    const panel = screen.getByRole("dialog", { name: "背景" })
    expect(within(panel).getAllByRole("button").every((b) => b.getAttribute("aria-pressed") === "false")).toBe(true)
    fireEvent.click(within(panel).getByRole("button", { name: "暗い背景" }))
    expect(rows().map((r: string[]) => r[2])).toEqual(["both", "dark"])
    fireEvent.click(within(panel).getByRole("button", { name: "明るい背景" }))
    expect(rows().map((r: string[]) => r[2])).toEqual(["both", "both"])
    expect(within(panel).getAllByRole("button").every((b) => b.getAttribute("aria-pressed") === "true")).toBe(true)
    fireEvent.click(within(panel).getByRole("button", { name: "暗い背景" }))
    expect(rows().map((r: string[]) => r[2])).toEqual(["light", "light"])
  })

  it("keeps one panel open at a time; Esc and a click outside close it", () => {
    renderWithIntl(<Harness initial={six()} />, { locale: "ja" })
    const kind = screen.getByRole("button", { name: "種類" })
    fireEvent.click(kind)
    fireEvent.click(screen.getByRole("button", { name: "背景" }))
    expect(screen.queryByRole("dialog", { name: "種類" })).toBeNull()
    expect(screen.getByRole("dialog", { name: "背景" })).toBeTruthy()

    fireEvent.click(kind)
    fireEvent.keyDown(screen.getByRole("button", { name: "写真" }), { key: "Escape" })
    expect(screen.queryByRole("dialog")).toBeNull()
    expect(document.activeElement).toBe(kind)

    fireEvent.click(kind)
    fireEvent.mouseDown(screen.getByTestId("rows"))
    expect(screen.queryByRole("dialog")).toBeNull()
    expect(kind.getAttribute("aria-expanded")).toBe("false")
  })

  it("names the files from a pattern, skipping taken names", () => {
    renderWithIntl(<Harness initial={six()} />, { locale: "ja" })
    fireEvent.click(screen.getByRole("button", { name: "名前" }))
    const pattern = screen.getByLabelText("名前の型")
    fireEvent.change(pattern, { target: { value: "office-{番号}" } })
    expect(screen.getByTestId("pattern-preview").textContent).toBe("office-1　office-3　office-4　…　office-7")
    fireEvent.keyDown(pattern, { key: "Enter" })
    expect(rows().map((r: string[]) => r[0])).toEqual(["office-1", "office-3", "office-4", "office-5", "office-6", "office-7"])
  })

  it("cuts the pattern names to maxAliasLength", () => {
    renderWithIntl(<Harness initial={six()} rules={testRules({ maxAliasLength: 10 })} />, { locale: "ja" })
    fireEvent.click(screen.getByRole("button", { name: "名前" }))
    const pattern = screen.getByLabelText("名前の型")
    fireEvent.change(pattern, { target: { value: "team photo {番号}" } })
    fireEvent.keyDown(pattern, { key: "Enter" })
    expect(rows().map((r: string[]) => r[0])).toEqual(Array(6).fill("team photo"))
  })

  it("adds a tag to every selected file", () => {
    renderWithIntl(<Harness initial={six()} />, { locale: "ja" })
    fireEvent.click(screen.getByRole("button", { name: "タグ" }))
    const input = screen.getByLabelText("選んだアセットに付けるタグ")
    fireEvent.change(input, { target: { value: "オフィス" } })
    fireEvent.keyDown(input, { key: "Enter" })
    expect(rows().every((r: string[][]) => r[3].includes("オフィス"))).toBe(true)
  })
})
