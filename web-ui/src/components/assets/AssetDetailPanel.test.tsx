// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * Asset detail panel: renaming and deleting go by the reference key, kind and intended
 * background save right away ("" clears; the two background buttons toggle on their own, both
 * pressed is "both"), the source kind label comes from `sourceKind`, and built-in assets show
 * their kind and background as text.
 */

import { beforeEach, describe, expect, it, vi } from "vitest"
import { act, fireEvent, screen, waitFor, within } from "@testing-library/react"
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
    source: "brand", key: "logo", label: "logo", aliases: [], ref: "assets:brand/logo", sourceKind: "user",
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
    api.updateAsset.mockResolvedValue(asset({ key: "brand-mark", label: "brand-mark", ref: "assets:brand/brand-mark" }))
    const onUpdated = renderPanel(asset())
    const input = screen.getByLabelText("Reference key")
    fireEvent.change(input, { target: { value: "brand-mark" } })
    fireEvent.blur(input)
    expect(await screen.findByText("Change the reference key to brand-mark?")).toBeTruthy()
    expect(screen.getByText("Decks that use the old key will no longer show this asset.")).toBeTruthy()
    await act(async () => { fireEvent.click(await screen.findByRole("button", { name: "Change key" })) })
    expect(api.updateAsset).toHaveBeenCalledWith("tok", "brand", "logo", { key: "brand-mark" })
    expect(onUpdated).toHaveBeenCalled()
  })

  it("saves the kind, toggles the background to both and clears it with \"\"", async () => {
    api.updateAsset.mockImplementation(async (_t: string, _s: string, _k: string, patch: Partial<AssetView>) => asset(patch))
    renderPanel(asset({ background: "dark" }))
    const kind = screen.getByLabelText("Kind") as HTMLSelectElement
    const background = screen.getByRole("group", { name: "Intended background" })
    const dark = within(background).getByRole("button", { name: "Dark background" })
    const light = within(background).getByRole("button", { name: "Light background" })
    const pressed = () => [dark.getAttribute("aria-pressed"), light.getAttribute("aria-pressed")]
    expect(pressed()).toEqual(["true", "false"])

    await act(async () => { fireEvent.change(kind, { target: { value: "logo" } }) })
    expect(api.updateAsset).toHaveBeenLastCalledWith("tok", "brand", "logo", { kind: "logo" })
    await waitFor(() => expect(kind.disabled).toBe(false))

    await act(async () => { fireEvent.click(light) })
    expect(api.updateAsset).toHaveBeenLastCalledWith("tok", "brand", "logo", { background: "both" })
    expect(pressed()).toEqual(["true", "true"])
    await waitFor(() => expect(dark.hasAttribute("disabled")).toBe(false))

    await act(async () => { fireEvent.click(dark) })
    expect(api.updateAsset).toHaveBeenLastCalledWith("tok", "brand", "logo", { background: "light" })
    await waitFor(() => expect(light.hasAttribute("disabled")).toBe(false))

    await act(async () => { fireEvent.click(light) })
    expect(api.updateAsset).toHaveBeenLastCalledWith("tok", "brand", "logo", { background: "" })
    expect(kind.value).toBe("logo")
    expect(pressed()).toEqual(["false", "false"])
  })

  it("labels the source kind from sourceKind and shows a built-in asset's kind and background as text", () => {
    renderPanel(asset({
      source: "aws", key: "lambda", label: "AWS Lambda", aliases: ["AWS Lambda"], ref: "assets:aws/lambda", sourceKind: "builtin",
      editable: false, kind: "icon", background: "light",
    }))
    expect(screen.getByText(/Standard · aws/)).toBeTruthy()
    expect(screen.getByText("AWS Lambda")).toBeTruthy()
    expect(screen.getByText("Kind: Icon")).toBeTruthy()
    expect(screen.getByText("Intended background: Light background")).toBeTruthy()
    expect(screen.queryByLabelText("Kind")).toBeNull()
  })

  it("shows a built-in asset made for both backgrounds as text", () => {
    renderPanel(asset({ sourceKind: "builtin", editable: false, background: "both" }))
    expect(screen.getByText("Intended background: Dark or light background")).toBeTruthy()
    expect(screen.queryByRole("group", { name: "Intended background" })).toBeNull()
  })
})
