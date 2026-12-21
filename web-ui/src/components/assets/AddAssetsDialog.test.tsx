// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * The dialog: an empty entry without Save, Cancel and Save apart, Esc and a click outside that
 * never close it, the confirm only after something was entered, ⌘A, the folder tag and the
 * reading count.
 */
import { beforeEach, describe, expect, it, vi } from "vitest"
import { act, fireEvent, screen, waitFor, within } from "@testing-library/react"
import { useEffect } from "react"

import { renderWithIntl } from "@/test/renderWithIntl"
import { testRules } from "@/test/assetRules"
import type { RawFile } from "@/lib/assets/collectFiles"
import type { SourceRow } from "@/services/assetService"

const api = vi.hoisted(() => ({ assetNames: vi.fn(), assetTags: vi.fn(), registerAssetsLocal: vi.fn() }))
// Hashing the files past `hash.after` waits for `hash.wait`, so a test can hold the reading open.
const hash = vi.hoisted(() => ({ count: 0, after: Infinity, wait: null as Promise<void> | null }))
vi.mock("@/lib/mode", () => ({ IS_LOCAL: true }))
vi.mock("@/lib/assets/contentHash", async (importOriginal) => {
  const original = await importOriginal<typeof import("@/lib/assets/contentHash")>()
  return {
    ...original,
    sha256Hex: async () => {
      const n = ++hash.count
      if (n > hash.after && hash.wait) await hash.wait
      return `h${n}`
    },
  }
})
vi.mock("@/services/assetService", async (importOriginal) => {
  const original = await importOriginal<typeof import("@/services/assetService")>()
  return { ...original, ...api }
})

import { AddAssetsDialog } from "./AddAssetsDialog"
import { useAssetImport, type UseAssetImport } from "./useAssetImport"

const SOURCES: SourceRow[] = [{ source: "brand", kind: "user", count: 2, description: "", enabled: true, editable: true, conflict: false }]
const handle = { current: null as UseAssetImport | null }
const imp = new Proxy({} as UseAssetImport, { get: (_t, key) => handle.current![key as keyof UseAssetImport] })

function Harness() {
  const value = useAssetImport({ rules: testRules(), idToken: "tok", ownSources: ["brand"], onSaved: () => {} })
  useEffect(() => { handle.current = value })
  return <AddAssetsDialog imp={value} rules={testRules()} sources={SOURCES} allSources={["brand", "aws"]} disabledSources={new Set()} />
}

const raw = (path: string): RawFile => ({ file: new Blob([`<svg>${path}</svg>`]), path: path.split("/") })

async function withFiles(paths: string[]) {
  renderWithIntl(<Harness />, { locale: "ja" })
  act(() => imp.addFiles(paths.map(raw), "brand"))
  await waitFor(() => expect(imp.loading).toBeNull())
  return screen.getByRole("dialog")
}

beforeEach(() => {
  Object.assign(hash, { count: 0, after: Infinity, wait: null })
  for (const fn of Object.values(api)) fn.mockReset()
  api.assetNames.mockResolvedValue([])
  api.assetTags.mockResolvedValue([])
})

describe("AddAssetsDialog", () => {
  it("opens empty as one drop target, without Save", () => {
    renderWithIntl(<Harness />, { locale: "ja" })
    act(() => imp.openEmpty("brand"))
    const dialog = screen.getByRole("dialog")
    expect(within(dialog).getByText("ファイルやフォルダをここにドロップ")).toBeTruthy()
    expect(within(dialog).getByRole("button", { name: "ファイルを選ぶ" })).toBeTruthy()
    expect(within(dialog).getByRole("button", { name: "フォルダを選ぶ" })).toBeTruthy()
    expect(within(dialog).queryByRole("button", { name: /件を保存/ })).toBeNull()
    expect(within(dialog).getByText(/ZIP もそのまま入れられます/)).toBeTruthy()
  })

  it("puts Cancel first and Save last, apart", async () => {
    const dialog = await withFiles(["a.svg", "b.svg"])
    const header = dialog.querySelector("header")!
    const buttons = within(header).getAllByRole("button")
    expect(buttons[0].textContent).toBe("キャンセル")
    expect(buttons[1].textContent).toBe("2 件を保存")
    expect(within(header).getByText("· 2 件")).toBeTruthy()
  })

  it("Esc in an opened file goes back to the list and never closes the dialog", async () => {
    const dialog = await withFiles(["a.svg", "b.svg"])
    fireEvent.click(within(dialog).getByText("a"))
    expect(within(dialog).getByTestId("tray-detail")).toBeTruthy()
    expect(within(dialog).getByRole("button", { name: "完了" })).toBeTruthy()
    expect(within(dialog).queryByRole("button", { name: "キャンセル" })).toBeNull()
    fireEvent.keyDown(within(dialog).getByRole("button", { name: "完了" }), { key: "Escape" })
    expect(within(dialog).queryByTestId("tray-detail")).toBeNull()
    fireEvent.keyDown(within(dialog).getByTestId("tray-grid"), { key: "Escape" })
    expect(screen.getByRole("dialog")).toBeTruthy()
    expect(imp.open).toBe(true)
  })

  it("does not close on a click outside", async () => {
    await withFiles(["a.svg"])
    fireEvent.pointerDown(document.body)
    fireEvent.mouseDown(document.body)
    expect(imp.open).toBe(true)
  })

  it("closes on Cancel right away after only reading, asks after an edit", async () => {
    let dialog = await withFiles(["a.svg"])
    fireEvent.click(within(dialog).getByRole("button", { name: "キャンセル" }))
    expect(imp.open).toBe(false)

    act(() => imp.addFiles([raw("b.svg")], "brand"))
    await waitFor(() => expect(imp.rows).toHaveLength(1))
    act(() => imp.updateRow(imp.rows[0].id, { displayName: "ロゴ" }))
    dialog = screen.getByRole("dialog")
    fireEvent.click(within(dialog).getByRole("button", { name: "キャンセル" }))
    const confirm = within(dialog).getByRole("alertdialog")
    expect(within(confirm).getByText("入力した内容は消えます")).toBeTruthy()
    expect(document.activeElement?.textContent).toBe("戻る")
    fireEvent.click(within(confirm).getByRole("button", { name: "戻る" }))
    expect(imp.open).toBe(true)
    fireEvent.click(within(dialog).getByRole("button", { name: "キャンセル" }))
    fireEvent.click(within(dialog).getByRole("button", { name: "消して閉じる" }))
    expect(imp.open).toBe(false)
  })

  it("locks Cancel, the destination and the files while saving, then reports", async () => {
    let finish: () => void = () => {}
    api.registerAssetsLocal.mockImplementation((_source: string, items: { key: string }[]) => new Promise((resolve) => {
      finish = () => resolve(items.map((item, index) => ({ index, status: "available", asset: { key: item.key, label: item.key } })))
    }))
    const dialog = await withFiles(["a.svg", "b.svg"])
    act(() => imp.updateRow(imp.rows[0].id, { displayName: "ロゴ" }))
    fireEvent.click(within(dialog).getByRole("button", { name: "2 件を保存" }))
    await waitFor(() => expect(api.registerAssetsLocal).toHaveBeenCalled())
    // The name field is saved as the first alias; a name equal to the key sends none.
    const sent = api.registerAssetsLocal.mock.calls[0][1] as { key: string; aliases?: string[] }[]
    expect(sent.map((i) => [i.key, i.aliases])).toEqual([["asset-1", ["ロゴ"]], ["b", undefined]])

    const cancel = within(dialog).getByRole("button", { name: "キャンセル" }) as HTMLButtonElement
    expect(cancel.disabled).toBe(true)
    fireEvent.click(cancel)
    expect(within(dialog).queryByRole("alertdialog")).toBeNull()
    act(() => imp.cancel())
    expect(imp.open).toBe(true)
    expect((within(dialog).getByRole("button", { name: /brand/ }) as HTMLButtonElement).disabled).toBe(true)
    fireEvent.click(within(dialog).getByText("b"))
    expect(within(dialog).queryByTestId("tray-detail")).toBeNull()
    fireEvent.keyDown(within(dialog).getByTestId("tray-grid"), { key: "a", metaKey: true })
    expect(within(dialog).queryByRole("toolbar")).toBeNull()

    await act(async () => finish())
    await waitFor(() => expect(imp.open).toBe(false))
    expect(imp.result?.added).toHaveLength(2)
  })

  it("goes back to the list when a save queued during reading starts", async () => {
    let read: () => void = () => {}
    Object.assign(hash, { after: 20, wait: new Promise<void>((resolve) => { read = resolve }) })
    api.registerAssetsLocal.mockImplementation(() => new Promise(() => {}))
    renderWithIntl(<Harness />, { locale: "ja" })
    act(() => imp.addFiles(Array.from({ length: 25 }, (_, i) => raw(`f${i}.svg`)), "brand"))
    await waitFor(() => expect(imp.rows).toHaveLength(20))
    const dialog = screen.getByRole("dialog")
    fireEvent.click(within(dialog).getByRole("button", { name: "20 件を保存" }))
    expect(within(dialog).getByRole("button", { name: "読み込み後に保存" })).toBeTruthy()
    fireEvent.click(within(dialog).getByText("f0"))
    expect(within(dialog).getByTestId("tray-detail")).toBeTruthy()

    await act(async () => read())
    await waitFor(() => expect(api.registerAssetsLocal).toHaveBeenCalled())
    expect(within(dialog).queryByTestId("tray-detail")).toBeNull()
    expect(within(dialog).getByText(/保存中/)).toBeTruthy()
  })

  it("keeps ⌘A from selecting the page text in an opened file", async () => {
    const dialog = await withFiles(["a.svg", "b.svg"])
    fireEvent.click(within(dialog).getByText("a"))
    const done = within(dialog).getByRole("button", { name: "完了" })
    expect(fireEvent.keyDown(done, { key: "a", metaKey: true })).toBe(false)
    expect(within(dialog).queryByRole("toolbar")).toBeNull()
  })

  it("selects everything with ⌘A and shows the bar", async () => {
    const dialog = await withFiles(["a.svg", "b.svg", "c.svg"])
    fireEvent.keyDown(within(dialog).getByTestId("tray-grid"), { key: "a", metaKey: true })
    expect(within(dialog).getByRole("toolbar")).toBeTruthy()
    expect(within(dialog).getByText("3 件を選択")).toBeTruthy()
    // "Select all" turns into "Clear selection" and the bar has its own clear button.
    expect(within(dialog).getAllByRole("button", { name: "選択を解除" })).toHaveLength(2)
    // Keys also work when the focus is on the dialog box (after a focused popover went away).
    fireEvent.keyDown(dialog, { key: "Escape" })
    expect(within(dialog).queryByRole("toolbar")).toBeNull()
    fireEvent.keyDown(dialog, { key: "a", metaKey: true })
    expect(within(dialog).getByRole("toolbar")).toBeTruthy()
  })

  it("shows the folder tag and takes it off every file", async () => {
    const dialog = await withFiles(["プレゼン素材/a.svg", "プレゼン素材/b.svg"])
    const tags = within(dialog).getByTestId("folder-tags")
    expect(within(tags).getByText("全件に付くタグ")).toBeTruthy()
    expect(within(tags).getByText("フォルダ名から")).toBeTruthy()
    fireEvent.click(within(tags).getByRole("button", { name: "プレゼン素材 のタグを全件から外す" }))
    expect(within(dialog).queryByTestId("folder-tags")).toBeNull()
    expect(imp.folderOff.has("プレゼン素材")).toBe(true)
  })

  it("shows the reading count while files are read", async () => {
    renderWithIntl(<Harness />, { locale: "ja" })
    act(() => imp.addFiles(Array.from({ length: 30 }, (_, i) => raw(`f${i}.svg`)), "brand"))
    expect(screen.getByRole("status").textContent).toContain("読み込み中 · 0 / 30")
    await waitFor(() => expect(imp.loading).toBeNull())
    expect(screen.queryByText(/読み込み中/)).toBeNull()
  })
})
