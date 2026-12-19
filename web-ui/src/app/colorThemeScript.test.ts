// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * The colour theme is on <html> before the first paint: the script layout.tsx puts in <head>
 * reads the stored id and sets `data-color-theme` synchronously, and every theme it can set
 * has its values in themes.css, which is loaded with the page.
 */
import { afterEach, describe, expect, it, vi } from "vitest"
import fs from "fs"
import path from "path"
import { COLOR_THEMES, COLOR_THEME_KEY, DEFAULT_COLOR_THEME, colorThemeScript } from "@/lib/colorTheme"

const html = document.documentElement
const run = () => new Function(colorThemeScript)()
const source = (file: string) => fs.readFileSync(path.resolve(process.cwd(), "src", file), "utf-8")
const others = COLOR_THEMES.map(({ id }) => id).filter((id) => id !== DEFAULT_COLOR_THEME)

afterEach(() => {
  vi.restoreAllMocks()
  localStorage.clear()
  html.removeAttribute("data-color-theme")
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

  it("is placed in <head> by layout.tsx", () => {
    const layout = source("app/layout.tsx")
    const head = layout.slice(layout.indexOf("<head>"), layout.indexOf("</head>"))
    expect(head).toContain("dangerouslySetInnerHTML={{ __html: colorThemeScript }}")
  })

  it.each(others)("can rely on themes.css for the values of %s", (id) => {
    expect(source("app/themes.css")).toContain(`:root[data-color-theme="${id}"]`)
  })
})
