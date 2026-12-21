// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * The colour theme: choosing one sets `data-color-theme` on <html> and the stored id (the
 * default's too), a remount reads it back, an id this build does not know draws the default,
 * and the browser's theme colour follows the theme and the brightness. With an organisation
 * pack: its themes come first and draw inline, its default is drawn until the user chooses,
 * and the choice of a built-in or an organisation theme is stored and kept (design 20 #2).
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { act, fireEvent, render, screen } from "@testing-library/react"
import { AppearanceProvider, useColorTheme } from "./AppearanceProvider"
import { COLOR_THEMES, COLOR_THEME_KEY, DEFAULT_COLOR_THEME, ORG_THEMES_KEY, getColorTheme } from "@/lib/colorTheme"
import { ORG_CHROME, builtinTokens, orgTheme, orgView, storeOrgCache } from "@/test/orgThemes"

const html = document.documentElement
const attribute = () => html.getAttribute("data-color-theme")
const metaColour = () => document.querySelector('meta[name="theme-color"]')?.getAttribute("content")

function Chooser() {
  const { colorTheme, setColorTheme, themes, orgDefault, orgPack } = useColorTheme()
  return (
    <div>
      <output>{colorTheme}</output>
      <p data-testid="org">{`${orgDefault ?? "-"} ${orgPack.status === "ready" ? orgPack.pack?.name ?? "-" : "-"}`}</p>
      {themes.map(({ id }) => (
        <button key={id} onClick={() => setColorTheme(id)}>{id}</button>
      ))}
    </div>
  )
}

/** Hands a `GET /org-pack` answer to the provider, as OrgPackSync does. */
function Receiver({ view }: { view: Parameters<ReturnType<typeof useColorTheme>["applyOrgPack"]>[0] }) {
  const { applyOrgPack } = useColorTheme()
  return <button onClick={() => applyOrgPack(view)}>receive</button>
}

const mount = () => render(<AppearanceProvider><Chooser /></AppearanceProvider>)

beforeEach(() => {
  // jsdom has no matchMedia; next-themes asks it for the system scheme.
  window.matchMedia = vi.fn().mockReturnValue({
    matches: false, media: "", addEventListener: vi.fn(), removeEventListener: vi.fn(), addListener: vi.fn(), removeListener: vi.fn(),
  })
  const meta = document.createElement("meta")
  meta.name = "theme-color"
  document.head.appendChild(meta)
})

afterEach(() => {
  localStorage.clear()
  html.removeAttribute("data-color-theme")
  html.removeAttribute("data-theme")
  html.removeAttribute("style")
  document.querySelector('meta[name="theme-color"]')?.remove()
})

describe("the colour theme", () => {
  it("draws the default with no attribute and nothing stored", () => {
    mount()
    expect(screen.getByRole("status").textContent).toBe(DEFAULT_COLOR_THEME)
    expect(attribute()).toBeNull()
    expect(localStorage.getItem(COLOR_THEME_KEY)).toBeNull()
  })

  it("puts the chosen theme on <html> and in localStorage", () => {
    mount()
    fireEvent.click(screen.getByRole("button", { name: "violet" }))
    expect(screen.getByRole("status").textContent).toBe("violet")
    expect(attribute()).toBe("violet")
    expect(localStorage.getItem(COLOR_THEME_KEY)).toBe("violet")
  })

  it("reads the stored theme back after a remount", () => {
    const first = mount()
    fireEvent.click(screen.getByRole("button", { name: "gruvbox" }))
    first.unmount()
    html.removeAttribute("data-color-theme")
    mount()
    expect(screen.getByRole("status").textContent).toBe("gruvbox")
    expect(attribute()).toBe("gruvbox")
  })

  it("stores ink when chosen", () => {
    localStorage.setItem(COLOR_THEME_KEY, "mono")
    mount()
    expect(attribute()).toBe("mono")
    fireEvent.click(screen.getByRole("button", { name: DEFAULT_COLOR_THEME }))
    expect(screen.getByRole("status").textContent).toBe(DEFAULT_COLOR_THEME)
    expect(attribute()).toBeNull()
    expect(localStorage.getItem(COLOR_THEME_KEY)).toBe(DEFAULT_COLOR_THEME)
  })

  it("draws the default for a stored id it does not know, and leaves it stored", () => {
    localStorage.setItem(COLOR_THEME_KEY, "from-a-later-version")
    html.setAttribute("data-color-theme", "from-a-later-version")
    mount()
    expect(screen.getByRole("status").textContent).toBe(DEFAULT_COLOR_THEME)
    expect(attribute()).toBeNull()
    expect(localStorage.getItem(COLOR_THEME_KEY)).toBe("from-a-later-version")
  })

  it("follows a choice made in another tab", () => {
    mount()
    localStorage.setItem(COLOR_THEME_KEY, "mono")
    act(() => {
      window.dispatchEvent(new StorageEvent("storage", { key: COLOR_THEME_KEY, newValue: "mono" }))
    })
    expect(screen.getByRole("status").textContent).toBe("mono")
    expect(attribute()).toBe("mono")
  })

  it("sets the browser's theme colour from the theme and the brightness", () => {
    mount()
    expect(metaColour()).toBe(getColorTheme(DEFAULT_COLOR_THEME).chrome.dark)
    fireEvent.click(screen.getByRole("button", { name: "gruvbox" }))
    expect(metaColour()).toBe(getColorTheme("gruvbox").chrome.dark)
  })

  it("uses the light scheme's theme colour in the light scheme", () => {
    localStorage.setItem("theme", "light")
    localStorage.setItem(COLOR_THEME_KEY, "violet")
    mount()
    expect(metaColour()).toBe(getColorTheme("violet").chrome.light)
    expect(getColorTheme("violet").chrome.light).not.toBe(getColorTheme("violet").chrome.dark)
  })

  it.each(["dark", "light"] as const)(
    "keeps the head script's theme colour through hydration in the %s scheme (no frame of the default's)",
    (brightness) => {
      localStorage.setItem("theme", brightness)
      localStorage.setItem(COLOR_THEME_KEY, "gruvbox")
      const meta = document.querySelector('meta[name="theme-color"]')!
      meta.setAttribute("content", getColorTheme("gruvbox").chrome[brightness])
      // Every colour the meta takes on the way (an old value is what the one before set).
      const observer = new MutationObserver(() => {})
      observer.observe(meta, { attributes: true, attributeFilter: ["content"], attributeOldValue: true })
      mount()
      const taken = [...observer.takeRecords().map((record) => record.oldValue), meta.getAttribute("content")]
      observer.disconnect()
      expect(new Set(taken)).toEqual(new Set([getColorTheme("gruvbox").chrome[brightness]]))
      expect(metaColour()).toBe(getColorTheme("gruvbox").chrome[brightness])
    },
  )

  it("makes the meta when the page has none", () => {
    document.querySelector('meta[name="theme-color"]')?.remove()
    localStorage.setItem(COLOR_THEME_KEY, "mono")
    mount()
    expect(document.querySelectorAll('meta[name="theme-color"]')).toHaveLength(1)
    expect(metaColour()).toBe(getColorTheme("mono").chrome.dark)
  })

  it("lists every theme of the manifest", () => {
    mount()
    expect(screen.getAllByRole("button").map((button) => button.textContent)).toEqual(COLOR_THEMES.map(({ id }) => id))
  })
})

describe("the organisation's themes", () => {
  const background = () => html.style.getPropertyValue("--dark-background")
  const violet = builtinTokens("violet")

  it("draws the organisation default inline when nothing is stored, and lists its themes first", () => {
    storeOrgCache({ default: "acme", items: [orgTheme("acme")] })
    mount()
    expect(screen.getByRole("status").textContent).toBe("acme")
    expect(screen.getByTestId("org").textContent).toBe("acme -")
    expect(attribute()).toBeNull()
    expect(background()).toBe(violet.dark.background)
    expect(metaColour()).toBe(ORG_CHROME.dark)
    expect(screen.getAllByRole("button").map((button) => button.textContent)).toEqual(["acme", ...COLOR_THEMES.map(({ id }) => id)])
  })

  it("stores ink chosen over the organisation default, and draws ink after a remount", () => {
    storeOrgCache({ default: "acme", items: [orgTheme("acme")] })
    const first = mount()
    fireEvent.click(screen.getByRole("button", { name: DEFAULT_COLOR_THEME }))
    expect(localStorage.getItem(COLOR_THEME_KEY)).toBe(DEFAULT_COLOR_THEME)
    expect(background()).toBe("")
    first.unmount()
    mount()
    expect(screen.getByRole("status").textContent).toBe(DEFAULT_COLOR_THEME)
    expect(attribute()).toBeNull()
    expect(background()).toBe("")
  })

  it("stores the id of an organisation theme when it is chosen", () => {
    storeOrgCache({ items: [orgTheme("acme")] })
    mount()
    expect(screen.getByRole("status").textContent).toBe(DEFAULT_COLOR_THEME)
    fireEvent.click(screen.getByRole("button", { name: "acme" }))
    expect(localStorage.getItem(COLOR_THEME_KEY)).toBe("acme")
    expect(screen.getByRole("status").textContent).toBe("acme")
    expect(background()).toBe(violet.dark.background)
  })

  it("follows an organisation theme chosen in another tab", () => {
    storeOrgCache({ items: [orgTheme("acme")] })
    mount()
    localStorage.setItem(COLOR_THEME_KEY, "acme")
    act(() => {
      window.dispatchEvent(new StorageEvent("storage", { key: COLOR_THEME_KEY, newValue: "acme" }))
    })
    expect(screen.getByRole("status").textContent).toBe("acme")
    expect(background()).toBe(violet.dark.background)
  })

  it("draws the organisation theme of an id it shares with a built-in one", () => {
    localStorage.setItem(COLOR_THEME_KEY, "violet")
    storeOrgCache({ items: [orgTheme("violet", { from: "gruvbox" })] })
    mount()
    expect(screen.getByRole("status").textContent).toBe("violet")
    expect(attribute()).toBeNull()
    expect(background()).toBe(builtinTokens("gruvbox").dark.background)
    expect(screen.getAllByRole("button").filter((button) => button.textContent === "violet")).toHaveLength(1)
  })

  it("takes a received pack: keeps it for the next paint and draws its default", () => {
    render(<AppearanceProvider><Receiver view={orgView({ default: "acme", hidden: ["mono"], items: [orgTheme("acme")] })} /></AppearanceProvider>)
    expect(background()).toBe("")
    fireEvent.click(screen.getByRole("button", { name: "receive" }))
    expect(JSON.parse(localStorage.getItem(ORG_THEMES_KEY)!)).toMatchObject({ v: 1, default: "acme", hidden: ["mono"] })
    expect(background()).toBe(violet.dark.background)
  })

  it("names the pack and leaves out the built-in themes it hides", () => {
    function Both() {
      return <><Chooser /><Receiver view={orgView({ default: "acme", hidden: ["mono"], items: [orgTheme("acme")] })} /></>
    }
    render(<AppearanceProvider><Both /></AppearanceProvider>)
    fireEvent.click(screen.getByRole("button", { name: "receive" }))
    expect(screen.getByRole("status").textContent).toBe("acme")
    expect(screen.getByTestId("org").textContent).toBe("acme Acme Test")
    const listed = screen.getAllByRole("button").map((button) => button.textContent).filter((text) => text !== "receive")
    expect(listed).toEqual(["acme", ...COLOR_THEMES.map(({ id }) => id).filter((id) => id !== "mono")])
  })

  it("falls back to the built-in themes when a received view has no pack", () => {
    storeOrgCache({ default: "acme", items: [orgTheme("acme")] })
    function Both() {
      return <><Chooser /><Receiver view={{ pack: null, defaults: { theme: null }, themes: { hidden: [], items: [] } }} /></>
    }
    render(<AppearanceProvider><Both /></AppearanceProvider>)
    expect(screen.getByRole("status").textContent).toBe("acme")
    fireEvent.click(screen.getByRole("button", { name: "receive" }))
    expect(screen.getByRole("status").textContent).toBe(DEFAULT_COLOR_THEME)
    expect(localStorage.getItem(ORG_THEMES_KEY)).toBeNull()
    expect(background()).toBe("")
  })
})
