// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
import { describe, expect, it, vi } from "vitest"
import { fireEvent, screen, within } from "@testing-library/react"

import { renderWithIntl } from "@/test/renderWithIntl"
import { testRules } from "@/test/assetRules"
import { importRow } from "@/test/importRows"
import { TrayGrid } from "./TrayGrid"
import { groupsOf, type ImportRow } from "./importRow"

function setup(rows: ImportRow[], extra: Partial<Parameters<typeof TrayGrid>[0]> = {}) {
  const props = {
    rows,
    groups: groupsOf(rows),
    selection: new Set<string>(),
    sameContent: new Map<string, string>(),
    metaOf: (r: ImportRow) => r.ownTags.join(" · "),
    skipped: [],
    overflow: 0,
    rules: testRules(),
    saving: false,
    onTileClick: vi.fn(),
    onCheck: vi.fn(),
    onSelectGroup: vi.fn(),
    onAddFiles: vi.fn(),
    ...extra,
  }
  renderWithIntl(<TrayGrid {...props} />, { locale: "ja" })
  return props
}

describe("TrayGrid", () => {
  it("lays the files out in six columns, then the files that cannot be added and the add tile", () => {
    const props = setup([importRow(1), importRow(2, { ownTags: ["brand"] })], {
      skipped: [{ path: "プレゼン素材/会社案内.pdf", reason: "unsupported_type" }, { path: "big.png", reason: "too_large" }],
    })
    const grid = screen.getByTestId("tray-grid")
    expect(grid.className).toContain("grid-cols-6")
    expect(screen.getByText("PDF は追加できません")).toBeTruthy()
    expect(screen.getByText("5 MB を超えるので追加できません")).toBeTruthy()
    const dim = screen.getByText("PDF").closest("[aria-disabled]")!
    expect(dim.getAttribute("role")).toBeNull()
    expect(dim.getAttribute("tabindex")).toBeNull()
    expect(screen.getByText("brand")).toBeTruthy()
    fireEvent.click(screen.getByRole("button", { name: /ファイルを追加/ }))
    expect(props.onAddFiles).toHaveBeenCalled()
  })

  it("passes Shift to the click and the check", () => {
    const props = setup([importRow(1), importRow(2)])
    fireEvent.click(screen.getByText("IMG_0002"), { shiftKey: true })
    expect(props.onTileClick).toHaveBeenCalledWith("row-2", true)
    fireEvent.click(screen.getByRole("button", { name: "IMG_0001 を選択" }))
    expect(props.onCheck).toHaveBeenCalledWith("row-1", false)
  })

  it("says which file a byte-identical copy repeats", () => {
    setup([importRow(1), importRow(2)], { sameContent: new Map([["row-2", "製品写真_正面"]]) })
    expect(screen.getByText("「製品写真_正面」と同じ画像")).toBeTruthy()
  })

  it("groups sub folders, each with its own Select all", () => {
    const rows = [importRow(1, { top: "kit", folders: ["logos"] }), importRow(2, { top: "kit", folders: ["logos"] }), importRow(3, { top: "kit" })]
    const props = setup(rows)
    const group = screen.getByRole("region", { name: "logos" })
    expect(within(group).getByText("2 件")).toBeTruthy()
    fireEvent.click(within(group).getByRole("button", { name: "すべて選択" }))
    expect(props.onSelectGroup).toHaveBeenCalledWith(["row-1", "row-2"])
  })
})
