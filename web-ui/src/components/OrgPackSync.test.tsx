// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * OrgPackSync asks for the organisation pack once per sign-in token and hands the answer to the
 * colour themes; without a token it asks nothing, and a failed answer marks the pack unknown and
 * keeps the themes kept from the last one.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { render, screen, waitFor } from "@testing-library/react"

const auth = vi.hoisted(() => ({ token: "token-1" as string | undefined }))
vi.mock("@/hooks/useAuth", () => ({ useAuth: () => ({ token: auth.token }) }))
vi.mock("@/services/orgPackService", () => ({ fetchOrgPack: vi.fn() }))

import { fetchOrgPack, type OrgPackView } from "@/services/orgPackService"
import { AppearanceProvider, useColorTheme } from "./AppearanceProvider"
import { OrgPackSync } from "./OrgPackSync"
import { ORG_THEMES_KEY } from "@/lib/colorTheme"
import { orgTheme, orgView, storeOrgCache } from "@/test/orgThemes"

function Drawn() {
  const { colorTheme, orgPack } = useColorTheme()
  return <output>{`${colorTheme} ${orgPack.status === "ready" ? orgPack.pack?.name ?? "-" : orgPack.status}`}</output>
}

const mount = () => render(<AppearanceProvider><OrgPackSync /><Drawn /></AppearanceProvider>)
const view = orgView({ default: "acme", items: [orgTheme("acme")] }) as OrgPackView

beforeEach(() => {
  window.matchMedia = vi.fn().mockReturnValue({
    matches: false, media: "", addEventListener: vi.fn(), removeEventListener: vi.fn(), addListener: vi.fn(), removeListener: vi.fn(),
  })
  auth.token = "token-1"
})

afterEach(() => {
  vi.mocked(fetchOrgPack).mockReset()
  localStorage.clear()
  document.documentElement.removeAttribute("data-color-theme")
  document.documentElement.removeAttribute("style")
})

describe("OrgPackSync", () => {
  it("asks with the token and draws the pack's default theme", async () => {
    vi.mocked(fetchOrgPack).mockResolvedValue(view)
    mount()
    await waitFor(() => expect(screen.getByRole("status").textContent).toBe("acme Acme Test"))
    expect(fetchOrgPack).toHaveBeenCalledExactlyOnceWith("token-1")
    expect(JSON.parse(localStorage.getItem(ORG_THEMES_KEY)!).default).toBe("acme")
  })

  it("asks again only when the token changes", async () => {
    vi.mocked(fetchOrgPack).mockResolvedValue(view)
    const { rerender } = mount()
    await waitFor(() => expect(screen.getByRole("status").textContent).toBe("acme Acme Test"))
    rerender(<AppearanceProvider><OrgPackSync /><Drawn /></AppearanceProvider>)
    expect(fetchOrgPack).toHaveBeenCalledTimes(1)
    auth.token = "token-2"
    rerender(<AppearanceProvider><OrgPackSync /><Drawn /></AppearanceProvider>)
    await waitFor(() => expect(fetchOrgPack).toHaveBeenCalledTimes(2))
    expect(fetchOrgPack).toHaveBeenLastCalledWith("token-2")
  })

  it("asks nothing before sign-in", () => {
    auth.token = undefined
    mount()
    expect(fetchOrgPack).not.toHaveBeenCalled()
  })

  it.each([
    ["an answer that is not OK", () => vi.mocked(fetchOrgPack).mockResolvedValue(null)],
    ["a request that fails", () => vi.mocked(fetchOrgPack).mockRejectedValue(new Error("offline"))],
  ])("marks the pack unknown and keeps the kept themes after %s", async (_, answer) => {
    const warn = vi.spyOn(console, "warn").mockImplementation(() => {})
    answer()
    storeOrgCache({ default: "acme", items: [orgTheme("acme")] })
    mount()
    expect(screen.getByRole("status").textContent).toBe("acme loading")
    await waitFor(() => expect(screen.getByRole("status").textContent).toBe("acme failed"))
    expect(localStorage.getItem(ORG_THEMES_KEY)).not.toBeNull()
    warn.mockRestore()
  })
})
