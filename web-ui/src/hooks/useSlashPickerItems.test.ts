// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
import { afterEach, describe, expect, it, vi } from "vitest"
import { act, renderHook } from "@testing-library/react"
import { intlWrapper } from "@/test/renderWithIntl"
import { FORMAT_HTML_ITEM } from "@/lib/slashToken"
import { fetchStyles, fetchTemplates, listPromptPresets } from "@/services/deckService"
import { useSlashPickerItems } from "./useSlashPickerItems"

vi.mock("@/services/deckService", () => ({
  fetchTemplates: vi.fn(),
  fetchStyles: vi.fn(),
  listPromptPresets: vi.fn(),
}))

const template = { name: "corporate", description: "Business", kind: "builtin", theme_colors: {}, fonts: {}, layout_count: 3 }
const style = { name: "lumina", description: "Editorial", kind: "builtin", html: "<p></p>" }
const preset = (id: string, title: string) => ({ id: id.repeat(32), title, description: "", body: `${title} body` })

afterEach(() => {
  vi.clearAllMocks()
})

async function ensure() {
  const { result } = renderHook(() => useSlashPickerItems("token"), { wrapper: intlWrapper() })
  let items: Awaited<ReturnType<typeof result.current.ensure>> = []
  await act(async () => { items = await result.current.ensure() })
  return { items, result }
}

describe("useSlashPickerItems", () => {
  it("offers prompt presets first, sorted by title, then templates, styles and the HTML format", async () => {
    vi.mocked(fetchTemplates).mockResolvedValue([template] as never)
    vi.mocked(fetchStyles).mockResolvedValue([style] as never)
    vi.mocked(listPromptPresets).mockResolvedValue([preset("b", "beta"), preset("a", "Alpha")])

    const { items, result } = await ensure()

    expect(listPromptPresets).toHaveBeenCalledWith("token")
    expect(items.map((item) => [item.kind, item.name])).toEqual([
      ["prompt", "Alpha"], ["prompt", "beta"], ["template", "corporate"], ["style", "lumina"], ["format", "html"],
    ])
    expect(items[0]).toMatchObject({ id: "a".repeat(32), body: "Alpha body", source: "user" })
    expect(result.current.items).toEqual(items)
  })

  it("still offers templates, styles and the HTML format when the presets fail to load", async () => {
    vi.mocked(fetchTemplates).mockResolvedValue([template] as never)
    vi.mocked(fetchStyles).mockResolvedValue([style] as never)
    vi.mocked(listPromptPresets).mockRejectedValue(new Error("HTTP 500"))

    const { items } = await ensure()

    expect(items.map((item) => item.kind)).toEqual(["template", "style", "format"])
    expect(items.slice(0, 2)).toMatchObject([{ source: "builtin" }, { source: "builtin" }])
    expect(items.at(-1)).toBe(FORMAT_HTML_ITEM)
  })
})
