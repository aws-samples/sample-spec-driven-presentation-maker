// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * PromptPresetDialog: the body's `/` picker inside the Radix dialog — templates, styles and
 * formats without the prompt section, a chosen style's token at the cursor, and Esc closing
 * the picker before the dialog.
 */

import { afterEach, describe, expect, it, vi } from "vitest"
import { fireEvent, screen, within } from "@testing-library/react"
import { renderWithIntl } from "@/test/renderWithIntl"
import { fetchStyles, fetchTemplates, listPromptPresets } from "@/services/deckService"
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

function renderDialog() {
  const onOpenChange = vi.fn()
  renderWithIntl(<PromptPresetDialog open idToken="tok" onOpenChange={onOpenChange} onSave={vi.fn(async () => true)} />)
  const dialog = screen.getByRole("dialog")
  const body = within(dialog).getByLabelText("Prompt") as HTMLTextAreaElement
  return { onOpenChange, dialog, body }
}

describe("PromptPresetDialog slash picker", () => {
  it("offers templates, styles and formats, without prompts, and inserts a style token at the cursor", async () => {
    const { body } = renderDialog()

    // The caret sits right after "/", before the rest of the line.
    fireEvent.change(body, { target: { value: "Use / please", selectionStart: 5, selectionEnd: 5 } })
    const listbox = await screen.findByRole("listbox")
    await within(listbox).findByRole("option", { name: /lumina/ })

    expect(fetchTemplates).toHaveBeenCalledWith("tok")
    expect(fetchStyles).toHaveBeenCalledWith("tok")
    expect(listPromptPresets).not.toHaveBeenCalled()
    expect(within(listbox).getAllByRole("heading").map((h) => h.textContent)).toEqual(["Template", "Style", "Format"])
    const kinds = screen.getByRole("group", { name: "Show" })
    expect(within(kinds).getAllByRole("button").map((b) => b.textContent)).toEqual(["All", "Template", "Style", "Format"])
    expect(body.getAttribute("aria-expanded")).toBe("true")

    fireEvent.click(within(listbox).getByRole("option", { name: /lumina/ }))

    expect(body.value).toBe("Use @style:lumina  please")
    expect(screen.queryByRole("listbox")).toBeNull()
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
