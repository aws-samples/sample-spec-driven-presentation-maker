// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * Assets page: guidance when the user has no sources, the disabled-source banner, search
 * results with their kind and image, the search warning, the read-only detail panel of a
 * built-in asset, and the "Add assets" dialog with the one-line result it leaves. The
 * organisation's and the built-in sources are one Standard group; a shadowed source is faint.
 */

import { beforeEach, describe, expect, it, vi } from "vitest"
import { act, fireEvent, screen, waitFor, within } from "@testing-library/react"
import { renderWithIntl } from "@/test/renderWithIntl"
import { testRules } from "@/test/assetRules"
import type { AssetView, SourceRow } from "@/services/assetService"

const api = vi.hoisted(() => ({
  listSources: vi.fn(),
  listAssets: vi.fn(),
  assetNames: vi.fn(),
  assetTags: vi.fn(),
  registerAssetsLocal: vi.fn(),
  searchAssets: vi.fn(),
  setSourceEnabled: vi.fn(),
  deleteSource: vi.fn(),
  deleteAsset: vi.fn(),
  updateAsset: vi.fn(),
}))

const mode = vi.hoisted(() => ({ local: false }))
vi.mock("@/lib/mode", () => ({
  get IS_LOCAL() { return mode.local },
  LocalOnly: () => null,
  CloudOnly: () => null,
}))
vi.mock("@/hooks/useAuth", () => {
  const auth = { isAuthenticated: true, user: { id_token: "tok", profile: { sub: "u1" } } }
  return { useAuth: () => auth }
})
vi.mock("@/components/AppShell", () => ({
  AppShell: ({ children }: { children: React.ReactNode }) => <>{children}</>,
}))
vi.mock("@/services/assetService", async (importOriginal) => {
  const original = await importOriginal<typeof import("@/services/assetService")>()
  return { ...original, ...api }
})

import AssetsPage from "./page"
import { announceOrgPackChange } from "@/services/orgPackService"

function source(name: string, kind: SourceRow["kind"], change: Partial<SourceRow> = {}): SourceRow {
  return { source: name, kind, count: 1, description: "", enabled: true, editable: kind === "user", conflict: false, ...change }
}

function asset(name: string, src: string, sourceKind: AssetView["sourceKind"]): AssetView {
  return {
    source: src, key: name, label: name, aliases: [], ref: `assets:${src}/${name}`, sourceKind, file: `${name}.svg`, format: "svg",
    tags: ["cloud"], description: "A lambda icon", aspectRatio: 1, editable: sourceKind === "user",
    url: `https://example.test/${src}/${name}.svg`,
  }
}

describe("Assets page", () => {
  beforeEach(() => {
    for (const fn of Object.values(api)) fn.mockReset()
    mode.local = false
    api.listAssets.mockImplementation(async (_t: string, { source: src, kind }: { source: string; kind: AssetView["sourceKind"] }) =>
      ({ assets: [asset("lambda", src, kind)], total: 1 }))
    api.assetNames.mockResolvedValue([])
    api.assetTags.mockResolvedValue([])
  })

  it("guides a user without sources to drop files", async () => {
    api.listSources.mockResolvedValue({ sources: [source("aws", "builtin")], rules: testRules() })
    renderWithIntl(<AssetsPage />)
    expect(await screen.findByText(/Drop logos or images here and the agent can use them/)).toBeTruthy()
  })

  it("shows the banner on a disabled source", async () => {
    api.listSources.mockResolvedValue({
      sources: [source("brand", "user", { enabled: false }), source("aws", "builtin")],
      rules: testRules(),
    })
    renderWithIntl(<AssetsPage />)
    expect(await screen.findByText(/This source is disabled/)).toBeTruthy()
    expect(screen.queryByText(/Drop logos or images here/)).toBeNull()
  })

  it("shows what the agent finds, one card per reference, with kind and image", async () => {
    api.listSources.mockResolvedValue({ sources: [source("brand", "user")], rules: testRules() })
    const mine = { ref: "assets:brand/logo", owner: "user", kind: "logo", sourceKind: "user", url: "https://example.test/logo.svg" }
    const named = { ref: "assets:brand/asset-1", owner: "user", label: "ロゴ 白抜き", sourceKind: "user", url: "https://example.test/a1.svg" }
    api.searchAssets.mockResolvedValue({
      results: [
        { query: "logo", matches: [mine, named, mine], total: 3 },
      ],
      warning: "Your own assets could not be loaded this time; retry to include them.",
    })
    renderWithIntl(<AssetsPage />)
    await screen.findByText("My sources")

    fireEvent.change(screen.getByLabelText("What the agent finds"), { target: { value: "logo" } })

    const results = await screen.findByTestId("search-results", {}, { timeout: 2000 })
    expect(api.searchAssets).toHaveBeenCalledWith("tok", "logo")
    const cards = within(results).getAllByRole("listitem")
    expect(cards).toHaveLength(2)
    expect(within(cards[0]).getByText("Mine")).toBeTruthy()
    // A match without a label is labelled with its key; one with a label shows the label.
    expect(within(cards[0]).getByText("logo")).toBeTruthy()
    expect(within(cards[0]).getByRole("img").getAttribute("src")).toBe("https://example.test/logo.svg")
    expect(within(cards[0]).getByRole("img").getAttribute("alt")).toBe("logo")
    expect(within(cards[1]).getByText("ロゴ 白抜き")).toBeTruthy()
    expect(screen.getByText("Your own assets could not be loaded. Try again.")).toBeTruthy()
    expect(screen.queryByText(/retry to include them/)).toBeNull()
  })

  it("opens a built-in asset read-only", async () => {
    api.listSources.mockResolvedValue({ sources: [source("aws", "builtin")], rules: testRules() })
    renderWithIntl(<AssetsPage />)

    fireEvent.click(await screen.findByRole("button", { name: "Show details of lambda" }))

    const panel = await screen.findByRole("complementary")
    expect(within(panel).getByText("Standard and external assets can only be viewed.")).toBeTruthy()
    expect(within(panel).getByText("assets:aws/lambda")).toBeTruthy()
    expect(within(panel).queryByLabelText("Reference key")).toBeNull()
    expect(within(panel).queryByRole("button", { name: "Delete asset" })).toBeNull()
    await waitFor(() => expect(api.listAssets).toHaveBeenCalledWith("tok", expect.objectContaining({ source: "aws", kind: "builtin" })))
  })

  it("groups the organisation's and the built-in sources under Standard, the organisation's first", async () => {
    api.listSources.mockResolvedValue({
      sources: [
        source("acme", "builtin", { shadowedBy: "org" }),
        source("aws", "builtin"),
        source("acme", "org"),
        source("brand", "user"),
        source("brand", "org", { shadowedBy: "user" }),
        source("local-icons", "external"),
      ],
      rules: testRules(),
    })
    renderWithIntl(<AssetsPage />, { locale: "ja" })
    const standard = (await screen.findByRole("heading", { name: "標準" })).closest("section") as HTMLElement
    expect(screen.queryByRole("heading", { name: /同梱|組織/ })).toBeNull()
    const rows = within(standard).getAllByRole("listitem")
    expect(rows.map((row) => within(row).getAllByRole("button")[0].firstChild?.textContent)).toEqual(["acme", "brand", "acme", "aws"])
    // The organisation's brand loses to the user's, the built-in acme to the organisation's.
    expect(within(rows[1]).getByText("同じ名前の自分のソースが使われています")).toBeTruthy()
    expect(rows[1].className).toContain("opacity-60")
    expect(within(rows[2]).getByText("同じ名前の標準のソースが使われています")).toBeTruthy()
    expect(rows[0].className).not.toContain("opacity-60")
    expect(screen.getByRole("heading", { name: "外部" })).toBeTruthy()
    expect(screen.getByRole("heading", { name: "自分のソース" })).toBeTruthy()
  })

  it("labels an organisation asset found by the agent as Standard", async () => {
    api.listSources.mockResolvedValue({ sources: [source("acme", "org")], rules: testRules() })
    api.searchAssets.mockResolvedValue({
      results: [{ query: "logo", matches: [{ ref: "assets:acme/logo", owner: "org", sourceKind: "org", url: "https://example.test/acme.svg" }], total: 1 }],
    })
    renderWithIntl(<AssetsPage />)
    await screen.findByRole("heading", { name: "Standard" })
    fireEvent.change(screen.getByLabelText("What the agent finds"), { target: { value: "logo" } })
    const results = await screen.findByTestId("search-results", {}, { timeout: 2000 })
    expect(within(within(results).getByRole("listitem")).getByText("Standard")).toBeTruthy()
  })

  it("opens the empty dialog from Add assets", async () => {
    api.listSources.mockResolvedValue({ sources: [source("brand", "user")], rules: testRules() })
    renderWithIntl(<AssetsPage />, { locale: "ja" })
    await screen.findByText("自分のソース")
    fireEvent.click(screen.getAllByRole("button", { name: "アセットを追加" })[0])
    const dialog = await screen.findByRole("dialog")
    expect(within(dialog).getByText("ファイルやフォルダをここにドロップ")).toBeTruthy()
    expect(within(dialog).getByRole("button", { name: /保存先|brand/ }).textContent).toContain("brand")
  })

  it("opens the dialog with the files dropped on the page and leaves one result line after saving", async () => {
    mode.local = true
    api.listSources.mockResolvedValue({ sources: [source("brand", "user")], rules: testRules() })
    api.registerAssetsLocal.mockImplementation(async (_s: string, items: { key: string }[]) => [
      { index: 0, status: "available", asset: { ...asset(items[0].key, "brand", "user") } },
      { index: 1, status: "rejected", code: "svg_active_content" },
    ])
    renderWithIntl(<AssetsPage />, { locale: "ja" })
    await screen.findByText("自分のソース")
    // Read in name order: bad.svg, then logo.svg (the one the server refuses).
    const files = [new File(["<svg/>"], "logo.svg"), new File(["<svg/>"], "bad.svg")]
    const target = screen.getByText("アセット", { selector: "h1" }).closest("div.relative")!
    await act(async () => {
      fireEvent.drop(target, { dataTransfer: { types: ["Files"], items: [], files } })
    })
    const dialog = await screen.findByRole("dialog")
    await within(dialog).findByText("2 件を保存")
    fireEvent.click(within(dialog).getByText("2 件を保存"))
    const result = await screen.findByTestId("import-result")
    expect(within(result).getByText("1 件を brand に追加しました")).toBeTruthy()
    expect(within(result).getByText("1 件は追加できませんでした")).toBeTruthy()
    fireEvent.click(within(result).getByRole("button", { name: "理由を見る" }))
    expect(within(result).getByText("logo.svg")).toBeTruthy()
    expect(within(result).getByText(/スクリプト|script/i)).toBeTruthy()
    expect(screen.queryByRole("dialog")).toBeNull()
  })

  it("reads the sources again when the organisation pack changes", async () => {
    api.listSources.mockResolvedValue({ sources: [source("aws", "builtin")], rules: testRules() })
    renderWithIntl(<AssetsPage />)
    await waitFor(() => expect(api.listSources).toHaveBeenCalledTimes(1))
    act(() => announceOrgPackChange())
    await waitFor(() => expect(api.listSources).toHaveBeenCalledTimes(2))
  })
})
