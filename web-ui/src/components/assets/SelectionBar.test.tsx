// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
import { describe, expect, it } from "vitest"
import { fireEvent, screen } from "@testing-library/react"
import { useState } from "react"

import { renderWithIntl } from "@/test/renderWithIntl"
import { testRules } from "@/test/assetRules"
import { importRow } from "@/test/importRows"
import { SelectionBar, type BarPop } from "./SelectionBar"
import type { ImportRow } from "./importRow"

function Harness({ initial }: { initial: ImportRow[] }) {
  const [rows, setRows] = useState(initial)
  const [pop, setPop] = useState<BarPop>(null)
  return (
    <>
      <SelectionBar
        rows={rows}
        taken={new Set(["office-2"])}
        pop={pop}
        onPop={setPop}
        rules={testRules()}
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
  it("sets the kind on every selected file and clears it on a second press", () => {
    renderWithIntl(<Harness initial={six()} />, { locale: "ja" })
    expect(screen.getByText("6 件を選択")).toBeTruthy()
    const photo = screen.getByRole("button", { name: "写真" })
    fireEvent.click(photo)
    expect(rows().every((r: string[]) => r[1] === "photo")).toBe(true)
    expect(photo.getAttribute("aria-pressed")).toBe("true")
    fireEvent.click(photo)
    expect(rows().every((r: string[]) => r[1] === "")).toBe(true)
  })

  it("turns each background side on and off for all", () => {
    renderWithIntl(<Harness initial={[importRow(1, { background: "light" }), importRow(2)]} />, { locale: "ja" })
    fireEvent.click(screen.getByRole("button", { name: "暗い背景" }))
    expect(rows().map((r: string[]) => r[2])).toEqual(["both", "dark"])
    fireEvent.click(screen.getByRole("button", { name: "暗い背景" }))
    expect(rows().map((r: string[]) => r[2])).toEqual(["light", ""])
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

  it("adds a tag to every selected file", () => {
    renderWithIntl(<Harness initial={six()} />, { locale: "ja" })
    fireEvent.click(screen.getByRole("button", { name: "タグ" }))
    const input = screen.getByLabelText("選んだアセットに付けるタグ")
    fireEvent.change(input, { target: { value: "オフィス" } })
    fireEvent.keyDown(input, { key: "Enter" })
    expect(rows().every((r: string[][]) => r[3].includes("オフィス"))).toBe(true)
  })
})
