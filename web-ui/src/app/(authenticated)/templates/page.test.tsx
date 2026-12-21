// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * Templates page: the user's own templates, then one Standard group (the organisation's
 * default, its other templates, the built-in ones) with the default marked; a note on a user
 * template that hides a standard one; the organisation's names refused in the user's language.
 */

import { beforeEach, describe, expect, it, vi } from "vitest"
import { act, fireEvent, screen, waitFor, within } from "@testing-library/react"
import { renderWithIntl } from "@/test/renderWithIntl"
import type { TemplateEntry } from "@/services/deckService"

const listed = vi.hoisted(() => ({ templates: [] as TemplateEntry[] }))

vi.mock("@/hooks/useAuth", () => {
  const auth = { isAuthenticated: true, user: { id_token: "tok", profile: { sub: "u1" } } }
  return { useAuth: () => auth }
})
vi.mock("@/services/deckService", () => ({
  fetchTemplates: vi.fn(async () => listed.templates),
  downloadTemplate: vi.fn(),
  uploadTemplate: vi.fn(async () => ({})),
  deleteTemplate: vi.fn(async () => ({})),
  updateTemplateDescription: vi.fn(async () => ({})),
  updateBuiltinTemplateNote: vi.fn(async () => ({})),
  renameTemplate: vi.fn(async () => ({})),
  setBuiltinHidden: vi.fn(async () => null),
}))
vi.mock("@/components/AppShell", () => ({
  AppShell: ({ children }: { children: React.ReactNode }) => <>{children}</>,
}))

import TemplatesPage from "./page"
import { fetchTemplates, renameTemplate, updateBuiltinTemplateNote, uploadTemplate } from "@/services/deckService"
import { announceOrgPackChange } from "@/services/orgPackService"

const template = (name: string, kind: TemplateEntry["kind"], more: Partial<TemplateEntry> = {}): TemplateEntry =>
  ({ name, kind, description: "", theme_colors: {}, fonts: {}, layout_count: 0, hidden: false, ...more })

describe("Templates page", () => {
  beforeEach(() => {
    vi.clearAllMocks()
    // The API's order: the default first, then builtin, org, user.
    listed.templates = [
      template("acme-16x9", "org", { default: true }),
      template("blank-light", "builtin"),
      template("acme-4x3", "org"),
      template("acme-wide", "user", { shadows: ["org"] }),
    ]
  })

  const section = (name: string) => screen.getByRole("heading", { name }).closest("section") as HTMLElement

  it("lists the organisation's and the built-in templates in one Standard group, the default first and marked", async () => {
    renderWithIntl(<TemplatesPage />, { locale: "ja" })
    await screen.findByRole("heading", { name: "標準テンプレート" })

    const standard = section("標準テンプレート")
    const names = within(standard).getAllByRole("heading", { level: 3 }).map((h) => h.textContent)
    expect(names).toEqual(["acme-16x9", "acme-4x3", "blank-light"])
    expect(within(standard).getAllByText("既定")).toHaveLength(1)
    expect(within(standard).queryByText(/組織/)).toBeNull()
    expect(within(standard).getByRole("button", { name: "acme-4x3 を非表示にする" })).toBeTruthy()

    const mine = section("マイテンプレート")
    expect(within(mine).getByText("acme-wide")).toBeTruthy()
    expect(within(mine).getByText("同じ名前の標準テンプレートが隠れています。名前を変えると表示されます")).toBeTruthy()
  })

  it("keeps the note of an organisation template the user edits", async () => {
    renderWithIntl(<TemplatesPage />)
    const standard = (await screen.findByRole("heading", { name: "Standard Templates" })).closest("section") as HTMLElement
    const card = within(standard).getByRole("heading", { name: "acme-4x3" }).closest("div.group") as HTMLElement
    fireEvent.click(within(card).getByText("Add description…"))
    const box = within(card).getByRole("textbox")
    fireEvent.change(box, { target: { value: "For board decks" } })
    fireEvent.keyDown(box, { key: "Enter" })
    await waitFor(() => expect(updateBuiltinTemplateNote).toHaveBeenCalledWith("acme-4x3", "For board decks", "tok"))
    expect(await within(card).findByText("For board decks")).toBeTruthy()
  })

  it("says the organisation uses a name the user tried to rename or upload to", async () => {
    vi.mocked(renameTemplate).mockResolvedValueOnce({ error: "acme-4x3 is used by your organisation", code: "name_reserved" })
    vi.mocked(uploadTemplate).mockResolvedValueOnce({ error: "acme-16x9 is used by your organisation", code: "name_reserved" })
    const { container } = renderWithIntl(<TemplatesPage />)
    const mine = (await screen.findByRole("heading", { name: "My Templates" })).closest("section") as HTMLElement

    fireEvent.click(within(mine).getByRole("heading", { name: "acme-wide" }))
    const field = within(mine).getByDisplayValue("acme-wide")
    fireEvent.change(field, { target: { value: "acme-x" } })
    fireEvent.keyDown(field, { key: "Enter" })
    expect(await within(mine).findByText("Your organization uses this name. Choose another.")).toBeTruthy()

    fireEvent.click(within(mine).getByText("Upload Template"))
    const input = container.ownerDocument.querySelector('input[type="file"][accept=".pptx"]') as HTMLInputElement
    fireEvent.change(input, { target: { files: [new File(["PK"], "acme-16x9.pptx")] } })
    fireEvent.click(screen.getByRole("button", { name: "Upload" }))
    await waitFor(() => expect(uploadTemplate).toHaveBeenCalled())
    expect(await screen.findAllByText("Your organization uses this name. Choose another.")).toHaveLength(2)
  })

  it("says the organisation uses the name of a listed organisation template without asking the server", async () => {
    renderWithIntl(<TemplatesPage />)
    const mine = (await screen.findByRole("heading", { name: "My Templates" })).closest("section") as HTMLElement
    fireEvent.click(within(mine).getByRole("heading", { name: "acme-wide" }))
    const field = within(mine).getByDisplayValue("acme-wide")
    fireEvent.change(field, { target: { value: "acme-4x3" } })
    fireEvent.keyDown(field, { key: "Enter" })
    expect(await within(mine).findByText("Your organization uses this name. Choose another.")).toBeTruthy()
    expect(renameTemplate).not.toHaveBeenCalled()
  })

  it("shows an error and a retry when the list cannot be read, not an empty list", async () => {
    vi.mocked(fetchTemplates).mockRejectedValueOnce(new Error("HTTP 500"))
    renderWithIntl(<TemplatesPage />, { locale: "ja" })
    expect(await screen.findByText("テンプレートを読み込めませんでした")).toBeTruthy()
    expect(screen.queryByRole("heading", { name: "マイテンプレート" })).toBeNull()

    fireEvent.click(screen.getByRole("button", { name: "再試行" }))
    expect(await screen.findByRole("heading", { name: "標準テンプレート" })).toBeTruthy()
    expect(screen.queryByText("テンプレートを読み込めませんでした")).toBeNull()
  })

  it("reads the list again when the organisation pack changes", async () => {
    renderWithIntl(<TemplatesPage />)
    await screen.findByRole("heading", { name: "Standard Templates" })
    expect(fetchTemplates).toHaveBeenCalledTimes(1)
    listed.templates = [template("blank-light", "builtin")]
    act(() => announceOrgPackChange())
    await waitFor(() => expect(fetchTemplates).toHaveBeenCalledTimes(2))
    await waitFor(() => expect(screen.queryByRole("heading", { name: "acme-16x9" })).toBeNull())
  })
})
