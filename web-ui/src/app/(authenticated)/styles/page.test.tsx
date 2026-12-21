// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * Styles page and the style chat: a new style's chat follows the agent's first save to the
 * style's preview without starting over, and the panel stays as the user left it on every
 * save after that. The list: the user's own styles, then one Standard group (the
 * organisation's default, its other styles, the built-in ones) with the default marked.
 */

import { beforeEach, describe, expect, it, vi } from "vitest"
import { act, fireEvent, screen, waitFor, within } from "@testing-library/react"
import { renderWithIntl } from "@/test/renderWithIntl"
import type { StyleEntry } from "@/services/deckService"

type ShellProps = {
  open: boolean
  onClose: () => void
  styleId: string
  onStyleSaved?: (saved: { title?: string; filename: string }) => Promise<void> | void
}

const { shell, listed } = vi.hoisted(() => ({
  shell: { mounts: 0, props: null as null | ShellProps },
  listed: { styles: [] as StyleEntry[] },
}))

vi.mock("@/hooks/useAuth", () => {
  const auth = { isAuthenticated: true, user: { id_token: "tok", profile: { sub: "u1" } } }
  return { useAuth: () => auth }
})
vi.mock("@/hooks/UseMobile", () => ({ useIsMobile: () => false }))
vi.mock("@/services/deckService", () => ({
  createReview: vi.fn(),
  fetchStyles: vi.fn(async () => listed.styles),
  fetchStylePreviewHtml: vi.fn(async () => ""),
  fetchStyleHtml: vi.fn(async () => ""),
  setBuiltinHidden: vi.fn(),
  saveUserStyle: vi.fn(async () => ({})),
  deleteUserStyle: vi.fn(async () => ({})),
  renameUserStyle: vi.fn(async () => ({})),
}))
vi.mock("@/components/AppShell", () => ({
  AppShell: ({ children }: { children: React.ReactNode }) => <>{children}</>,
}))
vi.mock("@/components/StyleSlidePreview", () => ({
  StyleSlidePreview: () => null,
  buildCoverDoc: () => "",
  splitStyleSlides: () => null,
}))
vi.mock("@/components/chat/StyleChatShell", async () => {
  const { useEffect } = await import("react")
  return {
    StyleChatShell: function StyleChatShell(props: ShellProps) {
      useEffect(() => { shell.mounts += 1 }, [])
      shell.props = props
      return (
        <div data-testid="chat" data-open={String(props.open)}>
          <button onClick={props.onClose}>close chat</button>
        </div>
      )
    },
  }
})

import StylesPage from "./page"
import { parseHash } from "@/hooks/useStyleWorkspace"
import { fetchStyles, renameUserStyle, saveUserStyle } from "@/services/deckService"
import { announceOrgPackChange } from "@/services/orgPackService"

const chat = () => screen.getByTestId("chat")
const save = async (filename: string) => {
  await act(async () => { await shell.props?.onStyleSaved?.({ filename, title: "Calm review — For quiet reviews" }) })
}

describe("Styles page chat", () => {
  beforeEach(() => {
    window.location.hash = ""
    shell.mounts = 0
    shell.props = null
    listed.styles = []
  })

  it("follows a new style's first save with the same chat, even before the list has the style", async () => {
    renderWithIntl(<StylesPage />)
    fireEvent.click(await screen.findByRole("button", { name: "Create with AI" }))
    await waitFor(() => expect(chat().dataset.open).toBe("true"))
    expect(shell.props?.styleId).toBe("")

    await save("calm-review.html")

    await waitFor(() => expect(window.location.hash).toBe("#calm-review"))
    await waitFor(() => expect(shell.props?.styleId).toBe("calm-review"))
    expect(screen.getByRole("heading", { name: "calm-review" })).toBeTruthy()
    expect(chat().dataset.open).toBe("true")
    expect(shell.mounts).toBe(1)

    fireEvent.click(screen.getByRole("button", { name: "close chat" }))
    await save("calm-review.html")
    expect(chat().dataset.open).toBe("false")
    expect(window.location.hash).toBe("#calm-review")
    expect(screen.getByRole("button", { name: "Edit with AI" })).toBeTruthy()
  })

  it("leaves a closed panel closed when the agent saves the style being edited", async () => {
    listed.styles = [{ name: "brand-blue", kind: "user", hidden: false } as StyleEntry]
    window.location.hash = "#brand-blue"
    renderWithIntl(<StylesPage />)
    fireEvent.click(await screen.findByRole("button", { name: "Edit with AI" }))
    expect(chat().dataset.open).toBe("true")
    fireEvent.click(screen.getByRole("button", { name: "close chat" }))

    await save("brand-blue.html")

    expect(chat().dataset.open).toBe("false")
    expect(window.location.hash).toBe("#brand-blue")
  })

  it("hides a new style's chat on close and keeps the session to reopen", async () => {
    window.location.hash = "#/create"
    renderWithIntl(<StylesPage />)
    await waitFor(() => expect(chat().dataset.open).toBe("true"))

    fireEvent.click(screen.getByRole("button", { name: "close chat" }))
    expect(chat().dataset.open).toBe("false")
    expect(window.location.hash).toBe("#/create")

    fireEvent.click(screen.getByRole("button", { name: "Open chat" }))
    expect(chat().dataset.open).toBe("true")
    expect(shell.mounts).toBe(1)
  })

  it("gives a style named create its own preview hash", () => {
    expect(parseHash("#create")).toEqual({ mode: "preview", name: "create" })
    expect(parseHash("#/create")).toEqual({ mode: "create" })
  })
})

describe("Styles page list", () => {
  const style = (name: string, kind: StyleEntry["kind"], more: Partial<StyleEntry> = {}) =>
    ({ name, description: "", html: "", kind, hidden: false, ...more }) as StyleEntry

  beforeEach(() => {
    window.location.hash = ""
    // The API's order: the default first, then user, org, builtin.
    listed.styles = [
      style("acme-standard", "org", { default: true }),
      style("acme-wide", "user", { shadows: ["org"] }),
      style("plain", "builtin"),
      style("acme-dark", "org"),
      style("ink", "builtin"),
    ]
  })

  const heading = (name: string) => screen.getByRole("heading", { name })

  it("lists the organisation's and the built-in styles in one Standard group, the default first and marked", async () => {
    renderWithIntl(<StylesPage />, { locale: "ja" })
    await screen.findByRole("heading", { name: "標準スタイル" })
    expect(screen.queryByRole("heading", { name: /組織|同梱|組み込み/ })).toBeNull()

    const standard = heading("標準スタイル").closest("section") as HTMLElement
    const names = within(standard).getAllByText(/^(acme-standard|acme-dark|plain|ink)$/)
    expect(names.map((el) => el.firstChild?.textContent)).toEqual(["acme-standard", "acme-dark", "plain", "ink"])
    // The default carries the mark; no row carries an organisation badge.
    expect(within(standard).getAllByText("既定")).toHaveLength(1)
    expect(names[0].textContent).toBe("acme-standard既定")
    expect(within(standard).queryByText(/組織/)).toBeNull()
    expect(within(standard).queryByText("acme-wide")).toBeNull()
    // An organisation style can be hidden like a built-in one.
    expect(within(standard).getByRole("button", { name: "acme-dark を非表示にする" })).toBeTruthy()

    const mine = heading("マイスタイル").closest("section") as HTMLElement
    expect(within(mine).getByText("acme-wide")).toBeTruthy()
    expect(within(mine).getByText("同じ名前の標準スタイルが隠れています。名前を変えると表示されます")).toBeTruthy()
  })

  it("says the organisation uses a name the user tried to import or rename to", async () => {
    vi.mocked(saveUserStyle).mockResolvedValueOnce({ error: "acme-standard is used by your organisation", code: "name_reserved" })
    vi.mocked(renameUserStyle).mockResolvedValueOnce({ error: "acme-dark is used by your organisation", code: "name_reserved" })
    const { container } = renderWithIntl(<StylesPage />)
    await screen.findByRole("heading", { name: "Standard Styles" })

    const input = container.querySelector('input[type="file"]') as HTMLInputElement
    fireEvent.change(input, { target: { files: [new File(["<html></html>"], "acme-standard.html", { type: "text/html" })] } })
    expect(await screen.findByText("Your organization uses this name. Choose another.")).toBeTruthy()

    fireEvent.click(screen.getByText("acme-wide"))
    const field = screen.getByDisplayValue("acme-wide")
    fireEvent.change(field, { target: { value: "acme-x" } })
    fireEvent.keyDown(field, { key: "Enter" })
    await waitFor(() => expect(renameUserStyle).toHaveBeenCalledWith("acme-wide", "acme-x", "tok"))
    expect(await screen.findAllByText("Your organization uses this name. Choose another.")).toHaveLength(2)
  })

  it("says the organisation uses the name of a listed organisation style without asking the server", async () => {
    renderWithIntl(<StylesPage />)
    await screen.findByRole("heading", { name: "Standard Styles" })
    fireEvent.click(screen.getByText("acme-wide"))
    const field = screen.getByDisplayValue("acme-wide")
    fireEvent.change(field, { target: { value: "acme-standard" } })
    fireEvent.keyDown(field, { key: "Enter" })
    expect(await screen.findByText("Your organization uses this name. Choose another.")).toBeTruthy()
    fireEvent.change(field, { target: { value: "plain" } })
    fireEvent.keyDown(field, { key: "Enter" })
    expect(await screen.findByText("Name already exists")).toBeTruthy()
    expect(renameUserStyle).not.toHaveBeenCalled()
  })

  it("shows an error and a retry when the list cannot be read, not an empty list", async () => {
    vi.mocked(fetchStyles).mockRejectedValueOnce(new Error("HTTP 500"))
    renderWithIntl(<StylesPage />, { locale: "ja" })
    expect(await screen.findByText("スタイルを読み込めませんでした")).toBeTruthy()
    expect(screen.queryByRole("heading", { name: "マイスタイル" })).toBeNull()

    fireEvent.click(screen.getByRole("button", { name: "再試行" }))
    expect(await screen.findByRole("heading", { name: "標準スタイル" })).toBeTruthy()
    expect(screen.queryByText("スタイルを読み込めませんでした")).toBeNull()
  })

  it("reads the list again when the organisation pack changes", async () => {
    renderWithIntl(<StylesPage />)
    await screen.findByRole("heading", { name: "Standard Styles" })
    const calls = vi.mocked(fetchStyles).mock.calls.length
    listed.styles = [style("plain", "builtin")]
    act(() => announceOrgPackChange())
    await waitFor(() => expect(fetchStyles).toHaveBeenCalledTimes(calls + 1))
    await waitFor(() => expect(screen.queryByText("acme-standard")).toBeNull())
  })
})
