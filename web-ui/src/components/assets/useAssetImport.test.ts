// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * The import session: rows appear as chunks are read, a valid folder name is proposed as a new
 * source, saving sends the reference key, the name field as the first alias and the folder tags to one source,
 * a save pressed while reading waits for it, and "Add again" keeps what was entered.
 */
import { beforeEach, describe, expect, it, vi } from "vitest"
import { act, renderHook, waitFor } from "@testing-library/react"

import { intlWrapper } from "@/test/renderWithIntl"
import { testRules } from "@/test/assetRules"
import type { RawFile } from "@/lib/assets/collectFiles"

const api = vi.hoisted(() => ({
  assetNames: vi.fn(),
  assetTags: vi.fn(),
  registerAssetsLocal: vi.fn(),
}))
vi.mock("@/lib/mode", () => ({ IS_LOCAL: true }))
vi.mock("@/services/assetService", async (importOriginal) => {
  const original = await importOriginal<typeof import("@/services/assetService")>()
  return { ...original, ...api }
})

import { useAssetImport } from "./useAssetImport"

const raw = (path: string, text = "<svg/>"): RawFile => ({ file: new Blob([text]), path: path.split("/") })

function setup(ownSources: string[] = ["brand"]) {
  const onSaved = vi.fn()
  const hook = renderHook(
    () => useAssetImport({ rules: testRules(), idToken: "tok", ownSources, onSaved }),
    { wrapper: intlWrapper("ja") },
  )
  return { ...hook, onSaved }
}

beforeEach(() => {
  for (const fn of Object.values(api)) fn.mockReset()
  api.assetNames.mockResolvedValue([])
  api.assetTags.mockResolvedValue([])
  api.registerAssetsLocal.mockImplementation(async (_source: string, items: { key: string }[]) =>
    items.map((item, index) => ({ index, status: "available", asset: { key: item.key, label: item.key } })))
})

describe("useAssetImport", () => {
  it("reads in chunks and shows the count while reading", async () => {
    const { result } = setup()
    act(() => result.current.addFiles(Array.from({ length: 45 }, (_, i) => raw(`IMG_${i}.svg`)), "brand"))
    expect(result.current.open).toBe(true)
    expect(result.current.loading).toEqual({ done: 0, total: 45 })
    await waitFor(() => expect(result.current.loading).toBeNull())
    expect(result.current.rows).toHaveLength(45)
    // Sorted by name with numbers compared as numbers.
    expect(result.current.rows.slice(0, 3).map((r) => r.displayName)).toEqual(["IMG_0", "IMG_1", "IMG_2"])
    expect(result.current.destination).toBe("brand")
  })

  it("proposes a folder name that is a valid new source, not one that is not", async () => {
    const a = setup()
    act(() => a.result.current.addFiles([raw("acme-icons/a.svg")], "brand"))
    await waitFor(() => expect(a.result.current.rows).toHaveLength(1))
    expect(a.result.current.destination).toBe("acme-icons")
    expect(a.result.current.destinationIsNew).toBe(true)

    const b = setup()
    act(() => b.result.current.addFiles([raw("プレゼン素材/a.svg")], "brand"))
    await waitFor(() => expect(b.result.current.rows).toHaveLength(1))
    expect(b.result.current.destination).toBe("brand")
  })

  it("hashes the bytes so identical files can be told apart", async () => {
    const { result } = setup()
    act(() => result.current.addFiles([raw("a.svg", "<svg>1</svg>"), raw("b.svg", "<svg>1</svg>"), raw("c.svg", "<svg>2</svg>")]))
    await waitFor(() => expect(result.current.rows).toHaveLength(3))
    const [a, b, c] = result.current.rows
    expect(a.hash).toBe(b.hash)
    expect(a.hash).not.toBe(c.hash)
  })

  it("saves keys, display names and folder tags into the one destination", async () => {
    api.assetNames.mockResolvedValue(["asset-7"])
    const { result, onSaved } = setup()
    act(() => result.current.addFiles([raw("プレゼン素材/ロゴ最終版.svg"), raw("プレゼン素材/logo_final(2).svg")], "brand"))
    await waitFor(() => expect(result.current.loading).toBeNull())
    await act(async () => result.current.save())
    await waitFor(() => expect(result.current.result).not.toBeNull())
    const [source, items] = api.registerAssetsLocal.mock.calls[0]
    expect(source).toBe("brand")
    expect(items.map((i: { key: string; aliases?: string[]; tags: string[] }) => [i.key, i.aliases, i.tags])).toEqual([
      ["logo_final-2", ["logo_final(2)"], ["プレゼン素材"]],
      ["asset-9", ["ロゴ最終版"], ["プレゼン素材"]],
    ])
    expect(result.current.open).toBe(false)
    expect(result.current.result!.added).toHaveLength(2)
    expect(onSaved).toHaveBeenCalledWith("brand")
  })

  it("saves a v2 manifest's first alias equal to the key with the other aliases after it", async () => {
    const manifest = JSON.stringify({
      format: "sdpm-assets/2",
      assets: { logo: { file: "logo.svg", aliases: ["logo", "Brand mark", "Mark"] } },
    })
    const { result } = setup()
    act(() => result.current.addFiles([raw("kit/manifest.json", manifest), raw("kit/logo.svg")], "brand"))
    await waitFor(() => expect(result.current.rows).toHaveLength(1))
    expect(result.current.rows[0]).toMatchObject({ displayName: "logo", fixedKey: "logo", extraAliases: ["Brand mark", "Mark"] })
    await act(async () => result.current.save())
    await waitFor(() => expect(result.current.result).not.toBeNull())
    const [, items] = api.registerAssetsLocal.mock.calls[0]
    expect(items).toHaveLength(1)
    expect(items[0]).toMatchObject({ key: "logo", aliases: ["logo", "Brand mark", "Mark"] })
  })

  it("waits for reading when saved while files are read", async () => {
    const { result } = setup()
    act(() => {
      result.current.addFiles(Array.from({ length: 30 }, (_, i) => raw(`f${i}.svg`)), "brand")
      result.current.save()
    })
    expect(result.current.saveQueued).toBe(true)
    await waitFor(() => expect(result.current.result).not.toBeNull())
    expect(api.registerAssetsLocal.mock.calls.flatMap((c) => c[1])).toHaveLength(30)
  })

  it("Add again reopens the failed files with their names and tags", async () => {
    api.registerAssetsLocal.mockImplementationOnce(async (_s: string, items: { key: string }[]) => [
      { index: 0, status: "available", asset: { key: items[0].key, label: items[0].key } },
      { index: 1, status: "rejected", code: "name_taken" },
    ])
    const { result } = setup()
    act(() => result.current.addFiles([raw("a.svg"), raw("b.svg")], "brand"))
    await waitFor(() => expect(result.current.rows).toHaveLength(2))
    const b = result.current.rows[1]
    act(() => result.current.updateRow(b.id, { displayName: "ロゴ", ownTags: ["brand"] }))
    await act(async () => result.current.save())
    await waitFor(() => expect(result.current.result?.failed).toHaveLength(1))
    act(() => result.current.retryFailed())
    expect(result.current.open).toBe(true)
    expect(result.current.rows.map((r) => [r.displayName, r.ownTags, r.state])).toEqual([["ロゴ", ["brand"], "queued"]])
  })

  it("Cancel forgets the files", async () => {
    const { result } = setup()
    act(() => result.current.addFiles([raw("a.svg")]))
    await waitFor(() => expect(result.current.rows).toHaveLength(1))
    act(() => result.current.cancel())
    expect(result.current.open).toBe(false)
    expect(result.current.rows).toEqual([])
  })
})
