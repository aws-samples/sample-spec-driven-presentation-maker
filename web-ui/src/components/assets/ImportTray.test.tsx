// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * Import tray: bulk tags over a Shift range, a new source made inline and checked against the
 * rules, and the save results shown as translated reasons with "Save again" only where the
 * user can fix the row.
 */

import { beforeEach, describe, expect, it, vi } from "vitest"
import { act, fireEvent, screen, waitFor, within } from "@testing-library/react"
import { useState } from "react"
import { renderWithIntl } from "@/test/renderWithIntl"
import { testRules } from "@/test/assetRules"
import type { SourceRow } from "@/services/assetService"
import type { TrayRow } from "@/components/assets/trayRow"

const api = vi.hoisted(() => ({
  requestUploadUrls: vi.fn(),
  putToS3: vi.fn(),
  registerAssets: vi.fn(),
  registerAssetsLocal: vi.fn(),
  assetNames: vi.fn(),
  deleteAsset: vi.fn(),
}))

vi.mock("@/services/assetService", async (importOriginal) => {
  const original = await importOriginal<typeof import("@/services/assetService")>()
  return { ...original, ...api }
})

import { ImportTray } from "./ImportTray"

const SOURCES: SourceRow[] = [
  { source: "aws", kind: "builtin", count: 10, description: "", enabled: true, editable: false, conflict: false },
  { source: "brand", kind: "user", count: 2, description: "", enabled: true, editable: true, conflict: false },
  { source: "old", kind: "user", count: 1, description: "", enabled: false, editable: true, conflict: false },
]

function row(i: number, change: Partial<TrayRow> = {}): TrayRow {
  return {
    id: `row-${i}`,
    file: new Blob(["<svg xmlns='http://www.w3.org/2000/svg'/>"], { type: "image/svg+xml" }),
    fileName: `logo-${i}.svg`,
    ext: ".svg",
    name: `logo-${i}`,
    source: "brand",
    tags: [],
    description: "",
    state: "queued",
    ...change,
  }
}

function Harness({ initial, onClose = () => {} }: { initial: TrayRow[]; onClose?: () => void }) {
  const [rows, setRows] = useState(initial)
  return (
    <ImportTray
      rows={rows}
      setRows={setRows}
      skipped={[]}
      overflow={0}
      rules={testRules()}
      sources={SOURCES}
      existingNames={{ brand: [] }}
      onSourceUsed={() => {}}
      idToken="tok"
      bg="light"
      onBgChange={() => {}}
      onSaved={() => {}}
      onClose={onClose}
    />
  )
}

const rowsOf = () => screen.getAllByRole("listitem").filter((li) => li.querySelector("input[type=checkbox]"))

describe("ImportTray", () => {
  beforeEach(() => {
    for (const fn of Object.values(api)) fn.mockReset()
  })

  it("adds a tag to every row of a Shift-click range", () => {
    renderWithIntl(<Harness initial={[row(1), row(2), row(3), row(4)]} />)
    fireEvent.click(screen.getByLabelText("Select logo-1.svg"))
    fireEvent.click(screen.getByLabelText("Select logo-3.svg"), { shiftKey: true })
    expect(screen.getByText("3 selected")).toBeTruthy()

    fireEvent.change(screen.getByLabelText("Tag for the selected rows"), { target: { value: "brand-kit" } })
    fireEvent.click(screen.getByRole("button", { name: "Add tag" }))

    const items = rowsOf()
    expect(items.slice(0, 3).every((li) => within(li).queryByText("brand-kit"))).toBe(true)
    expect(within(items[3]).queryByText("brand-kit")).toBeNull()
  })

  it("makes a new source inline and rejects invalid or reserved names", () => {
    renderWithIntl(<Harness initial={[row(1)]} />)
    const item = rowsOf()[0]
    fireEvent.change(within(item).getByRole("combobox"), { target: { value: "__new_source__" } })

    const input = within(item).getByLabelText("New source name")
    fireEvent.change(input, { target: { value: "My_Brand" } })
    fireEvent.click(within(item).getByRole("button", { name: "Create" }))
    expect(within(item).getByText(/Use 1-32 lowercase letters/)).toBeTruthy()

    fireEvent.change(input, { target: { value: "aws" } })
    fireEvent.click(within(item).getByRole("button", { name: "Create" }))
    expect(within(item).getByText("This source name is reserved")).toBeTruthy()

    fireEvent.change(input, { target: { value: "campaign" } })
    fireEvent.click(within(item).getByRole("button", { name: "Create" }))
    expect((within(item).getByRole("combobox") as HTMLSelectElement).value).toBe("campaign")
  })

  it("warns when the destination is a disabled source", () => {
    renderWithIntl(<Harness initial={[row(1, { source: "old" })]} />)
    expect(screen.getByText(/The destination is a disabled source/)).toBeTruthy()
  })

  it("shows rejected reasons by code and offers Save again only for retryable codes", async () => {
    api.requestUploadUrls.mockImplementation(async (_t: string, files: unknown[]) =>
      files.map((_, i) => ({ uploadId: `${i}`.padStart(32, "a"), ext: ".svg", presignedUrl: `https://s3/${i}`, requiredHeaders: {} })),
    )
    api.putToS3.mockResolvedValue(undefined)
    api.registerAssets.mockResolvedValue([
      { index: 0, status: "rejected", code: "name_taken", message: "SERVER ENGLISH 1" },
      { index: 1, status: "rejected", code: "svg_active_content", message: "SERVER ENGLISH 2" },
    ])
    renderWithIntl(<Harness initial={[row(1), row(2)]} />)

    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Save 2 assets" })) })

    await waitFor(() => expect(screen.getByText("0 added · 2 could not be imported")).toBeTruthy())
    const [first, second] = rowsOf()
    expect(within(first).getByText("This source already has an asset with this name")).toBeTruthy()
    expect(within(second).getByText(/SVG contains scripts/)).toBeTruthy()
    expect(screen.queryByText(/SERVER ENGLISH/)).toBeNull()
    expect(within(first).getByRole("button", { name: "Save again" })).toBeTruthy()
    expect(within(second).queryByRole("button", { name: "Save again" })).toBeNull()
  })

  it("marks a name the tray repeats in the same source and leaves it out of the save", () => {
    renderWithIntl(<Harness initial={[row(1), row(2, { name: "logo-1" })]} />)
    expect(screen.getAllByText("Another row in this source has the same name")).toHaveLength(2)
    expect(screen.getByText("Fix the rows marked in red to save them.")).toBeTruthy()
    expect((screen.getByRole("button", { name: "Save 0 assets" }) as HTMLButtonElement).disabled).toBe(true)
  })
})
