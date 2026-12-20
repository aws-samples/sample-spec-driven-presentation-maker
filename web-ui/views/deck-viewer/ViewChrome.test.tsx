// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0

import { afterEach, describe, expect, it, vi } from "vitest"
import { act, fireEvent, screen } from "@testing-library/react"
import fs from "fs"
import path from "path"
import { renderWithIntl } from "@/test/renderWithIntl"
import { App } from "./App"
import { createHost, type Host } from "./host"
import { deckPayload } from "./testing/fixtures"
import { installFakeBridge } from "./testing/fakeBridge"
import { REPO, viewSources } from "./testing/sources"
import { CHROME_ICONS, ViewChrome, ViewStatus } from "./ViewChrome"

const chrome = (name: string) => document.querySelector<HTMLElement>(`[data-chrome="${name}"]`)!

function stubHost(): Host {
  return {
    subscribe: () => () => {},
    getSnapshot: () => { throw new Error("not read by ViewChrome") },
    call: vi.fn(),
    sendMessage: vi.fn(),
    reload: vi.fn(),
    expand: vi.fn(),
    setHeld: vi.fn(),
    setLanguage: vi.fn(),
    setTheme: vi.fn(),
    bindFold: vi.fn(),
    bindFullScreen: vi.fn(),
    reportSize: vi.fn(),
  }
}

function drawChrome(host = stubHost(), canReload = true) {
  renderWithIntl(<ViewChrome host={host} canReload={canReload} languageChoice="default" themeChoice="default" />)
  return host
}

afterEach(() => {
  delete window.sdpmBridge
})

describe("the view's controls", () => {
  it("draw only icons the server's icons.svg has", () => {
    const icons = fs.readFileSync(path.join(REPO, "sdpm/sdpm/tools/apps/views/icons.svg"), "utf-8")
    const ids = [...icons.matchAll(/<symbol id="([^"]+)"/g)].map((m) => m[1])
    expect(CHROME_ICONS.filter((name) => !ids.includes(name))).toEqual([])
    const drawn = viewSources(".tsx").flatMap(({ text }) => [...text.matchAll(/name="(i-[\w-]+)"|"(i-[\w-]+)"/g)].map((m) => m[1] ?? m[2]))
    expect(drawn.filter((name) => !(CHROME_ICONS as readonly string[]).includes(name))).toEqual([])
  })

  it("ask the host for a display mode only through bridge.js's helpers, called in host.ts alone", () => {
    const sources = viewSources(".ts", ".tsx")
    expect(sources.map(({ file }) => file)).toContain("host.ts")
    expect(sources.filter(({ text }) => text.includes("requestDisplayMode")).map(({ file }) => file)).toEqual([])
    expect(sources.filter(({ text }) => /\bbridge\.(fullScreen|foldable)\(/.test(text)).map(({ file }) => file)).toEqual(["host.ts"])
  })

  it("give the fold and full-screen buttons to the host, with no click of React's own", () => {
    const host = drawChrome()
    expect(host.bindFold).toHaveBeenCalledWith(chrome("fold"), expect.any(Function))
    expect(host.bindFullScreen).toHaveBeenCalledWith(chrome("fullscreen"), expect.any(Function))
    expect(chrome("fold").getAttribute("aria-expanded")).toBeNull()
    expect(chrome("fullscreen").hidden).toBe(false)
  })

  it("name the fold and full-screen buttons as the helpers say", () => {
    const host = drawChrome()
    expect(chrome("fold").getAttribute("aria-label")).toBe("Fold this view away")
    expect(chrome("fold").querySelector("use")?.getAttribute("href")).toBe("#i-chev-up")
    const sayFold = vi.mocked(host.bindFold).mock.calls[0][1]
    const sayFull = vi.mocked(host.bindFullScreen).mock.calls[0][1]
    act(() => { sayFold(true); sayFull(true) })
    expect(chrome("fold").getAttribute("aria-label")).toBe("Open this view")
    expect(chrome("fold").querySelector("use")?.getAttribute("href")).toBe("#i-chev-down")
    expect(chrome("fullscreen").getAttribute("aria-label")).toBe("Exit full screen")
    expect(chrome("fullscreen").querySelector("use")?.getAttribute("href")).toBe("#i-shrink")
  })

  it("open the settings, and close them on Escape and on a click outside, telling the host the size each time", () => {
    const host = drawChrome()
    expect(chrome("settings-panel")).toBeNull()
    fireEvent.click(chrome("settings"))
    expect(chrome("settings-panel")).toBeTruthy()
    expect(chrome("settings").getAttribute("aria-expanded")).toBe("true")
    expect(host.reportSize).toHaveBeenCalledTimes(1)
    fireEvent.click(chrome("lang"))
    expect(chrome("settings-panel")).toBeTruthy()
    fireEvent.keyDown(document, { key: "Escape" })
    expect(chrome("settings-panel")).toBeNull()
    expect(host.reportSize).toHaveBeenCalledTimes(2)
    fireEvent.click(chrome("settings"))
    fireEvent.click(document.body)
    expect(chrome("settings-panel")).toBeNull()
    expect(host.reportSize).toHaveBeenCalledTimes(4)
  })

  it("have a status line that is a live region, empty and drawn as the gallery's #status", () => {
    renderWithIntl(<ViewStatus />)
    const status = chrome("status")
    expect(status.getAttribute("role")).toBe("status")
    expect(status.textContent).toBe("")
    expect(status.className.split(" ")).toEqual(expect.arrayContaining(["mt-2", "text-xs", "text-foreground-muted", "empty:mt-0"]))
  })

  it("hand the language and the theme chosen to the host", () => {
    const host = drawChrome()
    fireEvent.click(chrome("settings"))
    fireEvent.change(chrome("lang"), { target: { value: "ja" } })
    fireEvent.change(chrome("theme"), { target: { value: "dark" } })
    expect(host.setLanguage).toHaveBeenCalledWith("ja")
    expect(host.setTheme).toHaveBeenCalledWith("dark")
    expect([...chrome("lang").querySelectorAll("option")].map((o) => o.textContent)).toEqual(["Default", "English", "日本語"])
  })

  it("reload is disabled until the host has answered with a deck, then reads the deck again", async () => {
    document.body.innerHTML = `<div id="root"></div>`
    const bridge = installFakeBridge()
    bridge.answers.deck = deckPayload()
    const host = createHost({ clock: { now: () => 0, setTimeout: () => 0, clearTimeout: () => {} } })!
    renderWithIntl(<App host={host} />, { container: document.getElementById("root")! })
    expect((chrome("reload") as HTMLButtonElement).disabled).toBe(true)
    await act(async () => {
      bridge.toolResult({ structuredContent: { deck_id: "decks/q3" } })
      await bridge.resolveReady()
    })
    expect((chrome("reload") as HTMLButtonElement).disabled).toBe(false)
    const slidesTab = () => document.querySelector<HTMLElement>('[data-surface="tab"][data-tab="slides"]')!.textContent
    expect(slidesTab()).toContain("2")
    bridge.answers.deck = deckPayload({ slides: [{ slug: "a", built: true, preview: null }] })
    await act(async () => {
      fireEvent.click(chrome("reload"))
      await new Promise((resolve) => setTimeout(resolve, 0))
    })
    expect(slidesTab()).toContain("0/1")
  })
})
