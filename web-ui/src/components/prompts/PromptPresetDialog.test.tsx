// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * PromptPresetDialog: the body's `/` picker inside the Radix dialog — the other presets, templates,
 * styles and formats, a chosen style's token or preset's body at the cursor, and Esc closing the
 * picker before the dialog.
 */

import { afterEach, describe, expect, it, vi } from "vitest"
import { fireEvent, screen, within } from "@testing-library/react"
import { renderWithIntl } from "@/test/renderWithIntl"
import { fetchStyles, fetchTemplates, listPromptPresets } from "@/services/deckService"
import type { PromptPreset } from "@/lib/promptPresets"
import { PromptPresetDialog } from "./PromptPresetDialog"

vi.mock("@/services/deckService", () => ({
  fetchTemplates: vi.fn(async () => [
    { name: "corporate", description: "Business", source: "builtin", theme_colors: {}, fonts: {}, layout_count: 3 },
  ]),
  fetchStyles: vi.fn(async () => [{ name: "lumina", description: "Editorial", source: "builtin" }]),
  listPromptPresets: vi.fn(async () => [{ id: "a".repeat(32), title: "Weekly", description: "", body: "10 slides" }]),
}))

afterEach(() => {
  vi.clearAllMocks()
})

const weekly: PromptPreset = { id: "a".repeat(32), title: "Weekly", description: "", body: "Ten slides.\nUse @template:corporate" }
const editing: PromptPreset = { id: "b".repeat(32), title: "Wrap-up", description: "", body: "Close with next steps." }

function renderDialog(initial: PromptPreset | null = editing) {
  const onOpenChange = vi.fn()
  renderWithIntl(
    <PromptPresetDialog
      open
      initial={initial ?? undefined}
      presets={[weekly, editing]}
      idToken="tok"
      onOpenChange={onOpenChange}
      onSave={vi.fn(async () => true)}
    />,
  )
  const dialog = screen.getByRole("dialog")
  const body = within(dialog).getByLabelText("Prompt") as HTMLTextAreaElement
  return { onOpenChange, dialog, body }
}

describe("PromptPresetDialog slash picker", () => {
  it("offers the other presets, templates, styles and formats, and inserts a style token at the cursor", async () => {
    const { body } = renderDialog()

    // The caret sits right after "/", before the rest of the line.
    fireEvent.change(body, { target: { value: "Use / please", selectionStart: 5, selectionEnd: 5 } })
    const listbox = await screen.findByRole("listbox")
    await within(listbox).findByRole("option", { name: /lumina/ })

    expect(fetchTemplates).toHaveBeenCalledWith("tok")
    expect(fetchStyles).toHaveBeenCalledWith("tok")
    // The presets come from the page's list, not a second fetch.
    expect(listPromptPresets).not.toHaveBeenCalled()
    expect(within(listbox).getAllByRole("heading").map((h) => h.textContent)).toEqual(["Prompt", "Template", "Style", "Format"])
    const kinds = screen.getByRole("group", { name: "Show" })
    expect(within(kinds).getAllByRole("button").map((b) => b.textContent)).toEqual(["All", "Prompt", "Template", "Style", "Format"])
    expect(within(listbox).getByRole("option", { name: /Weekly/ })).toBeTruthy()
    expect(within(listbox).queryByRole("option", { name: /Wrap-up/ })).toBeNull()
    expect(body.getAttribute("aria-expanded")).toBe("true")

    fireEvent.click(within(listbox).getByRole("option", { name: /lumina/ }))

    expect(body.value).toBe("Use @style:lumina  please")
    expect(screen.queryByRole("listbox")).toBeNull()
  })

  it("inserts a copy of another preset's body in place of the slash fragment", async () => {
    const { body } = renderDialog()

    fireEvent.change(body, { target: { value: "Start. /wee", selectionStart: 11, selectionEnd: 11 } })
    const listbox = await screen.findByRole("listbox")
    expect(within(listbox).getAllByRole("option").map((o) => o.textContent)).toEqual([expect.stringContaining("Weekly")])

    fireEvent.click(within(listbox).getByRole("option", { name: /Weekly/ }))

    expect(body.value).toBe(`Start. ${weekly.body}`)
    expect(screen.queryByRole("listbox")).toBeNull()
  })

  it("offers every preset when creating one", async () => {
    const { body } = renderDialog(null)

    fireEvent.change(body, { target: { value: "/", selectionStart: 1, selectionEnd: 1 } })
    const listbox = await screen.findByRole("listbox")
    await within(listbox).findByRole("option", { name: /lumina/ })
    expect(within(listbox).getByRole("option", { name: /Weekly/ })).toBeTruthy()
    expect(within(listbox).getByRole("option", { name: /Wrap-up/ })).toBeTruthy()
  })

  it("offers nothing to choose while templates and styles are loading", async () => {
    let release: (v: never[]) => void = () => {}
    vi.mocked(fetchTemplates).mockImplementationOnce(() => new Promise((r) => { release = r }))
    const { body } = renderDialog()

    fireEvent.change(body, { target: { value: "/", selectionStart: 1, selectionEnd: 1 } })
    await screen.findByText("Loading…")
    fireEvent.keyDown(body, { key: "Enter" })
    expect(body.value).toBe("/")

    release([])
    const listbox = await screen.findByRole("listbox")
    expect(await within(listbox).findByRole("option", { name: /Weekly/ })).toBeTruthy()
  })

  it("closes the picker on Esc and leaves the dialog open; the next Esc closes the dialog", async () => {
    const { onOpenChange, dialog, body } = renderDialog()

    fireEvent.change(body, { target: { value: "/", selectionStart: 1, selectionEnd: 1 } })
    expect(await screen.findByRole("listbox")).toBeTruthy()

    fireEvent.keyDown(body, { key: "Escape" })
    expect(screen.queryByRole("listbox")).toBeNull()
    expect(onOpenChange).not.toHaveBeenCalled()
    expect(dialog.isConnected).toBe(true)

    fireEvent.keyDown(body, { key: "Escape" })
    expect(onOpenChange).toHaveBeenCalledWith(false)
  })
})
