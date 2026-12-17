// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * Asset detail panel: renaming and deleting go by the reference key, kind and intended
 * background save right away ("" clears), the source kind label comes from `sourceKind`, and
 * built-in assets show their kind and background as text.
 */

import { beforeEach, describe, expect, it, vi } from "vitest"
import { act, fireEvent, screen, waitFor } from "@testing-library/react"
import { renderWithIntl } from "@/test/renderWithIntl"
import { testRules } from "@/test/assetRules"
import type { AssetView } from "@/services/assetService"

const api = vi.hoisted(() => ({ updateAsset: vi.fn(), deleteAsset: vi.fn() }))
vi.mock("@/services/assetService", async (importOriginal) => {
  const original = await importOriginal<typeof import("@/services/assetService")>()
  return { ...original, ...api }
})

import { AssetDetailPanel } from "./AssetDetailPanel"

function asset(change: Partial<AssetView> = {}): AssetView {
  return {
    source: "brand", key: "logo", name: "logo", ref: "assets:brand/logo", sourceKind: "user",
    file: "logo.svg", format: "svg", tags: [], description: "", aspectRatio: 1, editable: true,
    url: "https://example.test/logo.svg", ...change,
  }
}

function renderPanel(view: AssetView, onUpdated = vi.fn()) {
  renderWithIntl(
    <AssetDetailPanel
      asset={view}
      rules={testRules()}
      idToken="tok"
      bg="light"
      onBgChange={() => {}}
      onClose={() => {}}
      onUpdated={onUpdated}
      onDeleted={() => {}}
      onNotify={() => {}}
      onImageError={() => {}}
    />,
  )
  return onUpdated
}

describe("AssetDetailPanel", () => {
  beforeEach(() => {
    api.updateAsset.mockReset()
    api.deleteAsset.mockReset()
  })

  it("renames by the reference key and sends the new one as key", async () => {
    api.updateAsset.mockResolvedValue(asset({ key: "brand-mark", name: "brand-mark", ref: "assets:brand/brand-mark" }))
    const onUpdated = renderPanel(asset())
    const input = screen.getByLabelText("Name")
    fireEvent.change(input, { target: { value: "brand-mark" } })
    fireEvent.blur(input)
    await act(async () => { fireEvent.click(await screen.findByRole("button", { name: "Rename" })) })
    expect(api.updateAsset).toHaveBeenCalledWith("tok", "brand", "logo", { key: "brand-mark" })
    expect(onUpdated).toHaveBeenCalled()
  })

  it("saves the kind and clears the background with \"\"", async () => {
    api.updateAsset.mockImplementation(async (_t: string, _s: string, _k: string, patch: Partial<AssetView>) => asset(patch))
    renderPanel(asset({ background: "dark" }))
    const kind = screen.getByLabelText("Kind") as HTMLSelectElement
    const background = screen.getByLabelText("Intended background") as HTMLSelectElement
    expect(background.value).toBe("dark")

    await act(async () => { fireEvent.change(kind, { target: { value: "logo" } }) })
    expect(api.updateAsset).toHaveBeenLastCalledWith("tok", "brand", "logo", { kind: "logo" })
    await waitFor(() => expect(kind.disabled).toBe(false))

    await act(async () => { fireEvent.change(background, { target: { value: "" } }) })
    expect(api.updateAsset).toHaveBeenLastCalledWith("tok", "brand", "logo", { background: "" })
    expect(kind.value).toBe("logo")
    expect(background.value).toBe("")
  })

  it("labels the source kind from sourceKind and shows a built-in asset's kind and background as text", () => {
    renderPanel(asset({
      source: "aws", key: "lambda", name: "AWS Lambda", ref: "assets:aws/lambda", sourceKind: "builtin",
      editable: false, kind: "icon", background: "light",
    }))
    expect(screen.getByText(/Built-in · aws/)).toBeTruthy()
    expect(screen.getByText("AWS Lambda")).toBeTruthy()
    expect(screen.getByText("Kind: Icon")).toBeTruthy()
    expect(screen.getByText("Intended background: Light background")).toBeTruthy()
    expect(screen.queryByLabelText("Kind")).toBeNull()
  })
})
