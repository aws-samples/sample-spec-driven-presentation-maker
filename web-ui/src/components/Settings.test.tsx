// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * Settings (local): agent selection toasts are translated and a failed save rolls back; the
 * Agents section is translated; the agent engine section is shown even when the agent
 * definitions cannot be listed. Appearance: brightness and the colour theme are two settings.
 * Organisation pack: Local installs (drop or file), replaces and removes (asked first) a pack and
 * lists its problems and a refused zip's reasons; a pack read from `org_dir` and a folder without
 * the install marker are only named; Cloud shows one read-only line.
 */

import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest"
import { fireEvent, screen, waitFor, within } from "@testing-library/react"
import { useEffect, type PropsWithChildren } from "react"
import { toast } from "sonner"
import { renderWithIntl } from "@/test/renderWithIntl"

const mode = vi.hoisted(() => ({ local: true }))
vi.mock("@/lib/mode", () => ({
  get IS_LOCAL() { return mode.local },
  LocalOnly: ({ children }: PropsWithChildren) => (mode.local ? <>{children}</> : null),
  CloudOnly: ({ children }: PropsWithChildren) => (mode.local ? null : <>{children}</>),
}))
vi.mock("sonner", () => ({ toast: { success: vi.fn(), error: vi.fn() } }))
vi.mock("@/services/orgPackService", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/services/orgPackService")>()),
  fetchOrgPack: vi.fn(),
  installOrgPack: vi.fn(),
  removeOrgPack: vi.fn(),
}))
vi.mock("@/services/localService", () => ({
  getAgentDefinitions: vi.fn(),
  listLocalModels: vi.fn(),
  updateAgentSelection: vi.fn(),
  getAgentEngine: vi.fn(),
  setAgentEngine: vi.fn(),
}))

import { getAgentDefinitions, getAgentEngine, listLocalModels, updateAgentSelection } from "@/services/localService"
import { fetchOrgPack, installOrgPack, removeOrgPack, onOrgPackChange, OrgPackError, type OrgPackView, type LocalOrgPack } from "@/services/orgPackService"
import { Settings } from "./Settings"
import { AppearanceProvider, useColorTheme } from "./AppearanceProvider"
import { COLOR_THEME_KEY } from "@/lib/colorTheme"
import { orgTheme, orgView, storeOrgCache } from "@/test/orgThemes"

// jsdom has no scrollIntoView; cmdk and ModelPicker call it.
beforeAll(() => {
  Element.prototype.scrollIntoView = vi.fn()
})

/** What `GET /api/org-pack` answers: no pack, or Acme Test read the way `local` says. */
function localView(local: Partial<LocalOrgPack> = {}, pack = true): OrgPackView {
  const base = orgView({}) as OrgPackView
  return {
    ...base,
    pack: pack ? { name: "Acme Test", version: "2026.12.21", description: "Acme's slides" } : null,
    local: { mode: pack ? "installed" : "none", location: "/home/u/.config/sdpm/org", installedAt: pack ? "2026-12-21T03:00:00Z" : null, problems: [], notices: [], ...local },
  }
}

beforeEach(() => {
  mode.local = true
  vi.mocked(fetchOrgPack).mockResolvedValue(localView({}, false))
})

const AGENTS = [
  { fileName: "a.json", name: "Agent A", description: "" },
  { fileName: "b.json", name: "Agent B", description: "" },
]

async function pickOrchestrator(locale: "en" | "ja") {
  renderWithIntl(<Settings open onOpenChange={() => {}} />, { locale })
  const trigger = await screen.findByLabelText(locale === "ja" ? "orchestrator エージェントを選択" : "Select orchestrator agent")
  await waitFor(() => expect(trigger.textContent).toContain("Agent A"))
  fireEvent.click(trigger)
  fireEvent.click(screen.getByRole("option", { name: /Agent B/ }))
  return trigger
}

describe("Settings (local) — agent selection", () => {
  beforeEach(() => {
    vi.mocked(getAgentDefinitions).mockResolvedValue({
      agents: AGENTS,
      selection: { orchestrator: "a.json", composer: "a.json", style: "a.json", translate: "a.json" },
    })
    vi.mocked(listLocalModels).mockResolvedValue([])
    vi.mocked(getAgentEngine).mockResolvedValue({ engine: "v2", default: "v3" })
  })

  afterEach(() => {
    vi.clearAllMocks()
  })

  it("shows the translated toast after saving", async () => {
    vi.mocked(updateAgentSelection).mockResolvedValue(undefined)
    const trigger = await pickOrchestrator("ja")
    await waitFor(() => expect(toast.success).toHaveBeenCalledWith(
      "orchestrator エージェントを更新しました",
      { description: "Agent B を使用します。次のチャットから反映され、現在のチャットには影響しません。" },
    ))
    expect(updateAgentSelection).toHaveBeenCalledWith({ orchestrator: "b.json" })
    expect(trigger.textContent).toContain("Agent B")
  })

  it("rolls the selection back and shows the translated error when the save fails", async () => {
    vi.mocked(updateAgentSelection).mockRejectedValue(new Error("HTTP 500"))
    const trigger = await pickOrchestrator("ja")
    await waitFor(() => expect(toast.error).toHaveBeenCalledWith("orchestrator エージェントを更新できませんでした"))
    expect(toast.success).not.toHaveBeenCalled()
    await waitFor(() => expect(trigger.textContent).toContain("Agent A"))
  })
})

describe("Settings (local) — sections", () => {
  afterEach(() => {
    vi.clearAllMocks()
  })

  it("translates the Agents section", async () => {
    vi.mocked(getAgentDefinitions).mockResolvedValue({
      agents: AGENTS,
      selection: { orchestrator: "a.json", composer: "a.json", style: "a.json", translate: "a.json" },
    })
    vi.mocked(listLocalModels).mockResolvedValue([])
    vi.mocked(getAgentEngine).mockResolvedValue({ engine: "v2", default: "v3" })
    renderWithIntl(<Settings open onOpenChange={() => {}} />, { locale: "ja" })
    expect(await screen.findByText("各役割で使うエージェント定義を選択します")).toBeTruthy()
    expect(screen.getByLabelText("orchestrator エージェントを選択")).toBeTruthy()
  })

  it("shows the agent engine even when the agent definitions cannot be listed", async () => {
    vi.mocked(getAgentDefinitions).mockRejectedValue(new Error("HTTP 500"))
    vi.mocked(listLocalModels).mockResolvedValue([])
    vi.mocked(getAgentEngine).mockResolvedValue({ engine: "v3", default: "v3" })
    renderWithIntl(<Settings open onOpenChange={() => {}} />, { locale: "en" })
    const v2 = await screen.findByRole("radio", { name: /^V2 \(previous\)/ })
    expect(v2).toBeTruthy()
    expect(screen.queryByText("Choose which agent definition each role uses.")).toBeNull()
  })
})

describe("Settings — colour theme", () => {
  beforeEach(() => {
    vi.mocked(getAgentDefinitions).mockResolvedValue({
      agents: AGENTS,
      selection: { orchestrator: "a.json", composer: "a.json", style: "a.json", translate: "a.json" },
    })
    vi.mocked(listLocalModels).mockResolvedValue([])
    vi.mocked(getAgentEngine).mockResolvedValue({ engine: "v2", default: "v3" })
    // jsdom has no matchMedia; next-themes asks it for the system scheme.
    window.matchMedia = vi.fn().mockReturnValue({
      matches: false, media: "", addEventListener: vi.fn(), removeEventListener: vi.fn(), addListener: vi.fn(), removeListener: vi.fn(),
    })
  })

  afterEach(() => {
    vi.clearAllMocks()
    localStorage.clear()
    document.documentElement.removeAttribute("data-color-theme")
    document.documentElement.removeAttribute("data-theme")
    document.documentElement.removeAttribute("style")
  })

  const open = (locale: "en" | "ja") =>
    renderWithIntl(<AppearanceProvider><Settings open onOpenChange={() => {}} /></AppearanceProvider>, { locale })

  it("lists the four themes under their translated names, next to brightness", async () => {
    open("ja")
    const group = await screen.findByRole("radiogroup", { name: "配色" })
    expect(within(group).getAllByRole("radio").map((radio) => radio.textContent)).toEqual(["紺 + オレンジ", "紫", "モノクロ", "Gruvbox 風"])
    expect(screen.getByRole("radiogroup", { name: "明るさ" })).toBeTruthy()
  })

  it("checks the stored theme", async () => {
    localStorage.setItem(COLOR_THEME_KEY, "mono")
    open("en")
    const group = await screen.findByRole("radiogroup", { name: "Colour theme" })
    const checked = within(group).getAllByRole("radio").filter((radio) => radio.getAttribute("aria-checked") === "true")
    expect(checked.map((radio) => radio.textContent)).toEqual(["Monochrome"])
  })

  it("changes the theme of the page on a click", async () => {
    open("en")
    const group = await screen.findByRole("radiogroup", { name: "Colour theme" })
    expect(within(group).getByRole("radio", { name: "Navy + Orange" }).getAttribute("aria-checked")).toBe("true")
    fireEvent.click(within(group).getByRole("radio", { name: "Violet" }))
    expect(document.documentElement.getAttribute("data-color-theme")).toBe("violet")
    expect(localStorage.getItem(COLOR_THEME_KEY)).toBe("violet")
    expect(within(group).getByRole("radio", { name: "Violet" }).getAttribute("aria-checked")).toBe("true")
    fireEvent.click(within(group).getByRole("radio", { name: "Navy + Orange" }))
    expect(document.documentElement.hasAttribute("data-color-theme")).toBe(false)
    expect(localStorage.getItem(COLOR_THEME_KEY)).toBe("ink")
  })

  it("lists the organisation's themes first under their own names, its default marked", async () => {
    storeOrgCache({ default: "acme", items: [orgTheme("acme", { name: "Acme Blue" }), orgTheme("violet", { name: "Acme Violet" })] })
    open("ja")
    const group = await screen.findByRole("radiogroup", { name: "配色" })
    expect(within(group).getAllByRole("radio").map((radio) => radio.textContent)).toEqual(["Acme Blue既定", "Acme Violet", "紺 + オレンジ", "モノクロ", "Gruvbox 風"])
    expect(within(group).getByRole("radio", { name: /Acme Blue/ }).getAttribute("aria-checked")).toBe("true")
  })
})

describe("Settings — organisation pack", () => {
  beforeEach(() => {
    vi.mocked(getAgentDefinitions).mockResolvedValue({ agents: [], selection: { orchestrator: "", composer: "", style: "", translate: "" } })
    vi.mocked(listLocalModels).mockResolvedValue([])
    vi.mocked(getAgentEngine).mockResolvedValue({ engine: "v3", default: "v3" })
  })

  afterEach(() => {
    vi.clearAllMocks()
    localStorage.clear()
    document.documentElement.removeAttribute("style")
  })

  const section = async () => {
    const heading = await screen.findByRole("heading", { name: "Organization pack" })
    return heading.closest("section") as HTMLElement
  }
  const zip = () => new File(["PK"], "acme.zip", { type: "application/zip" })

  it("installs a dropped zip, then reads the pack again and shows it", async () => {
    vi.mocked(installOrgPack).mockResolvedValue({ pack: { name: "Acme Test", version: "2026.12.21" }, same: false, counts: {}, notices: [] })
    renderWithIntl(<AppearanceProvider><Settings open onOpenChange={() => {}} /></AppearanceProvider>)
    const drop = await screen.findByTestId("org-pack-drop")
    expect(within(drop).getByText("Drop your organization pack's zip here")).toBeTruthy()

    vi.mocked(fetchOrgPack).mockResolvedValue(localView())
    const changed = vi.fn()
    const off = onOrgPackChange(changed)
    const file = zip()
    fireEvent.drop(drop, { dataTransfer: { files: [file] } })

    await waitFor(() => expect(toast.success).toHaveBeenCalledWith("Installed Acme Test v2026.12.21"))
    // The open page is told, so its Standard lists are read again.
    await waitFor(() => expect(changed).toHaveBeenCalledTimes(1))
    off()
    expect(installOrgPack).toHaveBeenCalledWith(file)
    const box = await section()
    expect(await within(box).findByText("Acme Test v2026.12.21")).toBeTruthy()
    expect(within(box).getByText("Acme's slides")).toBeTruthy()
    expect(within(box).getByText(/^Installed Dec 21, 2026$/)).toBeTruthy()
    expect(screen.queryByTestId("org-pack-drop")).toBeNull()
  })

  it("lists the reasons a zip was refused and installs nothing", async () => {
    vi.mocked(installOrgPack).mockRejectedValue(
      new OrgPackError(400, "pack_invalid", "The pack was refused.", ["styles/acme.html: <script> is not allowed", "policy.yaml: unknown style plain-x"]),
    )
    renderWithIntl(<Settings open onOpenChange={() => {}} />)
    fireEvent.change(await screen.findByTestId("org-pack-file"), { target: { files: [zip()] } })

    await waitFor(() => expect(toast.error).toHaveBeenCalledWith("Couldn't install the organization pack", { description: "The pack was refused." }))
    const box = await section()
    expect(within(box).getByText("Why it was refused")).toBeTruthy()
    expect(within(box).getByText("styles/acme.html: <script> is not allowed")).toBeTruthy()
    expect(within(box).getByText("policy.yaml: unknown style plain-x")).toBeTruthy()
    expect(screen.getByTestId("org-pack-drop")).toBeTruthy()
  })

  it("replaces an installed pack with a new zip", async () => {
    vi.mocked(fetchOrgPack).mockResolvedValue(localView())
    vi.mocked(installOrgPack).mockResolvedValue({ pack: { name: "Acme Test", version: "2026.12.22" }, same: false, counts: {}, notices: [] })
    renderWithIntl(<Settings open onOpenChange={() => {}} />, { locale: "ja" })
    const box = (await screen.findByRole("heading", { name: "組織パック" })).closest("section") as HTMLElement
    expect(await within(box).findByRole("button", { name: "新しい zip で差し替え" })).toBeTruthy()
    expect(within(box).getByText("2026年12月21日にインストール")).toBeTruthy()

    fireEvent.change(within(box).getByTestId("org-pack-file"), { target: { files: [zip()] } })
    await waitFor(() => expect(toast.success).toHaveBeenCalledWith("Acme Test v2026.12.22 をインストールしました"))
    expect(fetchOrgPack).toHaveBeenCalledTimes(2)
  })

  it("asks before removing the pack, then falls back to no pack", async () => {
    vi.mocked(fetchOrgPack).mockResolvedValue(localView())
    vi.mocked(removeOrgPack).mockResolvedValue({ removed: true })
    renderWithIntl(<Settings open onOpenChange={() => {}} />)
    const box = await section()
    fireEvent.click(await within(box).findByRole("button", { name: "Remove" }))

    const dialog = await screen.findByRole("alertdialog")
    expect(within(dialog).getByText("Remove the organization pack?")).toBeTruthy()
    expect(within(dialog).getByText("This cannot be undone.")).toBeTruthy()
    expect(removeOrgPack).not.toHaveBeenCalled()

    vi.mocked(fetchOrgPack).mockResolvedValue(localView({}, false))
    fireEvent.click(within(dialog).getByRole("button", { name: "Remove" }))
    await waitFor(() => expect(toast.success).toHaveBeenCalledWith("Removed the organization pack"))
    expect(removeOrgPack).toHaveBeenCalledTimes(1)
    expect(await screen.findByTestId("org-pack-drop")).toBeTruthy()
  })

  it("lists the pack's problems and notices", async () => {
    vi.mocked(fetchOrgPack).mockResolvedValue(localView({
      problems: ["themes/acme.json: the contrast of text on ground is too low"],
      notices: ["plain is now also a built-in; the organisation's one is used"],
    }))
    renderWithIntl(<Settings open onOpenChange={() => {}} />)
    const box = await section()
    expect(await within(box).findByText("themes/acme.json: the contrast of text on ground is too low")).toBeTruthy()
    expect(within(box).getByText("Problems")).toBeTruthy()
    expect(within(box).getByText("plain is now also a built-in; the organisation's one is used")).toBeTruthy()
    expect(within(box).getByText("Notices")).toBeTruthy()
  })

  it("only names the folder of a pack read from org_dir", async () => {
    vi.mocked(fetchOrgPack).mockResolvedValue(localView({ mode: "folder", location: "/srv/acme-pack", installedAt: null }))
    renderWithIntl(<Settings open onOpenChange={() => {}} />, { locale: "ja" })
    const box = (await screen.findByRole("heading", { name: "組織パック" })).closest("section") as HTMLElement
    expect(await within(box).findByText("/srv/acme-pack から読み込み中")).toBeTruthy()
    expect(within(box).queryByRole("button")).toBeNull()
    expect(screen.queryByTestId("org-pack-drop")).toBeNull()
  })

  it("says how to install a folder that was not installed with sdpm", async () => {
    vi.mocked(fetchOrgPack).mockResolvedValue(localView({ mode: "unmarked", installedAt: null }, false))
    renderWithIntl(<Settings open onOpenChange={() => {}} />, { locale: "ja" })
    const box = (await screen.findByRole("heading", { name: "組織パック" })).closest("section") as HTMLElement
    const hint = await within(box).findByText((_, el) => el?.tagName === "P" && el.textContent === "sdpm org install で入れてください")
    expect(within(hint).getByText("sdpm org install").tagName).toBe("CODE")
    expect(within(box).queryByRole("button")).toBeNull()
  })

  describe("Cloud", () => {
    function Apply({ view }: { view: OrgPackView | null }) {
      const { applyOrgPack } = useColorTheme()
      useEffect(() => { if (view) applyOrgPack(view) }, [view, applyOrgPack])
      return null
    }

    it("shows the deployed pack on one read-only line", async () => {
      mode.local = false
      renderWithIntl(
        <AppearanceProvider><Apply view={orgView({}) as OrgPackView} /><Settings open onOpenChange={() => {}} /></AppearanceProvider>,
        { locale: "ja" },
      )
      const box = (await screen.findByRole("heading", { name: "組織パック" })).closest("section") as HTMLElement
      expect(await within(box).findByText("Acme Test v2026.12.21")).toBeTruthy()
      expect(within(box).queryByRole("button")).toBeNull()
      expect(fetchOrgPack).not.toHaveBeenCalled()
    })

    function Fail() {
      const { orgPackFailed } = useColorTheme()
      useEffect(() => { orgPackFailed() }, [orgPackFailed])
      return null
    }

    it("says there is no pack only when the answer has none", async () => {
      mode.local = false
      renderWithIntl(
        <AppearanceProvider><Apply view={{ ...orgView({}), pack: null } as OrgPackView} /><Settings open onOpenChange={() => {}} /></AppearanceProvider>,
      )
      const box = await section()
      expect(await within(box).findByText("No organization pack")).toBeTruthy()
    })

    it("says it is loading before the answer", async () => {
      mode.local = false
      renderWithIntl(<AppearanceProvider><Settings open onOpenChange={() => {}} /></AppearanceProvider>, { locale: "ja" })
      const box = (await screen.findByRole("heading", { name: "組織パック" })).closest("section") as HTMLElement
      expect(within(box).getByText("読み込み中…")).toBeTruthy()
      expect(within(box).queryByText("組織パックはありません")).toBeNull()
    })

    it("says the pack could not be read after a failed answer", async () => {
      mode.local = false
      renderWithIntl(<AppearanceProvider><Fail /><Settings open onOpenChange={() => {}} /></AppearanceProvider>, { locale: "ja" })
      const box = (await screen.findByRole("heading", { name: "組織パック" })).closest("section") as HTMLElement
      expect(await within(box).findByText("組織パックを読み込めませんでした")).toBeTruthy()
      expect(within(box).queryByText("組織パックはありません")).toBeNull()
    })
  })
})
