// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * The colour theme is on <html> before the first paint: the script layout.tsx puts in <head>
 * reads the stored id and sets `data-color-theme` synchronously, and every theme it can set
 * has its values in themes.css, which is loaded with the page. The same script makes the one
 * `<meta name="theme-color">` there is, with the colour of the stored theme and brightness.
 */
import { afterEach, describe, expect, it, vi } from "vitest"
import fs from "fs"
import path from "path"
import {
  BRIGHTNESS_KEY, COLOR_THEMES, COLOR_THEME_KEY, DEFAULT_COLOR_THEME, colorThemeScript, getColorTheme,
} from "@/lib/colorTheme"

const html = document.documentElement
const run = () => new Function(colorThemeScript)()
const source = (file: string) => fs.readFileSync(path.resolve(process.cwd(), "src", file), "utf-8") // nosemgrep: path-join-resolve-traversal — test reads fixed source files named in this file
const others = COLOR_THEMES.map(({ id }) => id).filter((id) => id !== DEFAULT_COLOR_THEME)
const chromeMetas = () => [...document.querySelectorAll('meta[name="theme-color"]')].map((meta) => meta.getAttribute("content"))
const systemIs = (dark: boolean) => {
  window.matchMedia = vi.fn().mockReturnValue({ matches: dark }) as unknown as typeof window.matchMedia
}

afterEach(() => {
  vi.restoreAllMocks()
  localStorage.clear()
  html.removeAttribute("data-color-theme")
  document.querySelectorAll('meta[name="theme-color"]').forEach((meta) => meta.remove())
})

describe("the colour theme script", () => {
  it.each(others)("sets the stored theme %s on <html> as it runs", (id) => {
    localStorage.setItem(COLOR_THEME_KEY, id)
    run()
    expect(html.getAttribute("data-color-theme")).toBe(id)
  })

  it("sets nothing when no theme is stored", () => {
    run()
    expect(html.hasAttribute("data-color-theme")).toBe(false)
  })

  it("sets nothing for the default theme", () => {
    localStorage.setItem(COLOR_THEME_KEY, DEFAULT_COLOR_THEME)
    run()
    expect(html.hasAttribute("data-color-theme")).toBe(false)
  })

  it("sets nothing for an id that is not a theme", () => {
    localStorage.setItem(COLOR_THEME_KEY, 'x"><script>')
    run()
    expect(html.hasAttribute("data-color-theme")).toBe(false)
  })

  it("does not throw when the storage cannot be read", () => {
    vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
      throw new Error("denied")
    })
    expect(run).not.toThrow()
    expect(html.hasAttribute("data-color-theme")).toBe(false)
  })

  it.each(COLOR_THEMES.map(({ id }) => id))("gives the browser's chrome the colour of %s in the stored brightness", (id) => {
    localStorage.setItem(COLOR_THEME_KEY, id)
    for (const brightness of ["light", "dark"] as const) {
      localStorage.setItem(BRIGHTNESS_KEY, brightness)
      run()
      expect(chromeMetas()).toEqual([getColorTheme(id).chrome[brightness]])
    }
  })

  it("gives the browser's chrome the default theme's dark colour when nothing is stored", () => {
    run()
    expect(chromeMetas()).toEqual([getColorTheme(DEFAULT_COLOR_THEME).chrome.dark])
  })

  it.each([[true, "dark"], [false, "light"]] as const)(
    "follows the system when the stored brightness is system (dark: %s)",
    (dark, brightness) => {
      systemIs(dark)
      localStorage.setItem(BRIGHTNESS_KEY, "system")
      localStorage.setItem(COLOR_THEME_KEY, "mono")
      run()
      expect(chromeMetas()).toEqual([getColorTheme("mono").chrome[brightness]])
    },
  )

  it("gives the default theme's colour for an id that is not a theme, in the stored brightness", () => {
    localStorage.setItem(COLOR_THEME_KEY, "constructor")
    localStorage.setItem(BRIGHTNESS_KEY, "light")
    run()
    expect(html.hasAttribute("data-color-theme")).toBe(false)
    expect(chromeMetas()).toEqual([getColorTheme(DEFAULT_COLOR_THEME).chrome.light])
  })

  it("still makes the meta when the storage cannot be read", () => {
    vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
      throw new Error("denied")
    })
    run()
    expect(chromeMetas()).toEqual([getColorTheme(DEFAULT_COLOR_THEME).chrome.dark])
  })

  it("is the only maker of the meta: layout.tsx exports no themeColor for React to hydrate", () => {
    // React keys a <meta> it hydrates by its content: one whose colour the script had changed
    // would not be found, and a second meta with the exported colour would be added.
    expect(source("app/layout.tsx")).not.toMatch(/themeColor\s*:/)
  })

  it("is placed in <head> by layout.tsx", () => {
    const layout = source("app/layout.tsx")
    const head = layout.slice(layout.indexOf("<head>"), layout.indexOf("</head>"))
    expect(head).toContain("dangerouslySetInnerHTML={{ __html: colorThemeScript }}")
  })

  it.each(others)("can rely on themes.css for the values of %s", (id) => {
    expect(source("app/themes.css")).toContain(`:root[data-color-theme="${id}"]`)
  })
})
