// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * Organisation themes: a value reaches a style property only in the form `Colour.css()` writes;
 * a theme is used only when its table is whole; the list is the organisation's themes, then the
 * built-in ones it neither replaces nor hides; the theme drawn is the first of stored choice,
 * organisation default, product default and first row; an organisation theme is drawn inline
 * and a built-in one by the attribute; the cache is used only when every part of it passes.
 */
import { afterEach, describe, expect, it, vi } from "vitest"
import fs from "fs"
import path from "path"
import {
  COLOR_THEMES, COLOR_THEME_ATTRIBUTE, DEFAULT_COLOR_THEME, ORG_THEMES_KEY, TOKEN_NAMES,
  applyChromeColor, applyTheme, composeThemes, getColorTheme, isTokenValue, orgThemesFromView, pickTheme,
  readOrgCache, resolveTheme, validOrgTheme, writeOrgCache, type OrgThemes,
} from "./colorTheme"
import { ORG_CHROME, builtinTokens, orgCache, orgTheme, orgView, storeOrgCache } from "@/test/orgThemes"

const html = document.documentElement
const css = (file: string) => fs.readFileSync(path.resolve(process.cwd(), "src/app", file), "utf-8") // nosemgrep: path-join-resolve-traversal — test reads the two generated stylesheets named here
const ids = (rows: readonly { id: string }[]) => rows.map(({ id }) => id)
const org = (parts: Partial<OrgThemes>): OrgThemes => ({ default: null, hidden: [], ...parts, items: parts.items ?? [] })

afterEach(() => {
  vi.restoreAllMocks()
  localStorage.clear()
  html.removeAttribute(COLOR_THEME_ATTRIBUTE)
  html.removeAttribute("style")
  document.querySelectorAll('meta[name="theme-color"]').forEach((meta) => meta.remove())
})

describe("isTokenValue", () => {
  it.each(["tokens.css", "themes.css"])("passes every value of %s", (file) => {
    const values = [...css(file).matchAll(/--(?:dark|light)-[a-z0-9-]+:\s*([^;]+);/g)].map((m) => m[1].trim())
    expect(values.length).toBeGreaterThan(TOKEN_NAMES.length)
    expect(values.filter((value) => !isTokenValue(value))).toEqual([])
  })

  it.each([
    "url(https://example.com/x.png)", "#ffffff; background: red", "oklch(0.5 0.1 200)}", "red", "#FFFFFF",
    "#fff", "oklch(0.5 0.1 200) ", "oklch(1.5 0.1 200)", "var(--dark-background)", "", 7, null,
  ])("fails %j", (value) => {
    expect(isTokenValue(value)).toBe(false)
  })
})

describe("validOrgTheme", () => {
  it("keeps a whole theme and leaves out names this build does not know", () => {
    const item = orgTheme("acme")
    item.tokens.dark["not-a-token"] = "#000000"
    const valid = validOrgTheme(item)!
    expect(valid.id).toBe("acme")
    expect(Object.keys(valid.tokens.dark).sort()).toEqual([...TOKEN_NAMES].sort())
    expect(valid.tokens.light).toEqual(builtinTokens("violet").light)
  })

  it.each([
    ["a missing token", (item: ReturnType<typeof orgTheme>) => { delete item.tokens.light.background }],
    ["a value of another form", (item: ReturnType<typeof orgTheme>) => { item.tokens.dark.background = "url(x)" }],
    ["an id of another form", (item: ReturnType<typeof orgTheme>) => { item.id = "Acme Corp" }],
    ["a chrome colour of another form", (item: ReturnType<typeof orgTheme>) => { item.chrome.dark = "red" }],
    ["a swatch colour of another form", (item: ReturnType<typeof orgTheme>) => { item.swatch.light.here = "#abc" }],
  ])("leaves out a theme with %s, with a warning", (_, spoil) => {
    const warn = vi.spyOn(console, "warn").mockImplementation(() => {})
    const item = orgTheme("acme")
    spoil(item)
    expect(validOrgTheme(item)).toBeNull()
    expect(warn).toHaveBeenCalledOnce()
  })
})

describe("orgThemesFromView", () => {
  it("is null without a pack", () => {
    expect(orgThemesFromView({ pack: null, defaults: { theme: null }, themes: { hidden: [], items: [] } })).toBeNull()
  })

  it("takes the default, the hidden ids and the themes that pass", () => {
    vi.spyOn(console, "warn").mockImplementation(() => {})
    const broken = { ...orgTheme("broken"), tokens: { dark: {}, light: {} } }
    const themes = orgThemesFromView(orgView({ default: "acme", hidden: ["mono"], items: [orgTheme("acme"), broken] }))!
    expect(themes.default).toBe("acme")
    expect(themes.hidden).toEqual(["mono"])
    expect(ids(themes.items)).toEqual(["acme"])
  })
})

describe("composeThemes and pickTheme", () => {
  it("lists the organisation's themes first, then the built-in ones but those it replaces or hides", () => {
    const composed = composeThemes(COLOR_THEMES, org({ hidden: ["mono"], items: [orgTheme("acme"), orgTheme("violet")] }))
    expect(ids(composed)).toEqual(["acme", "violet", ...ids(COLOR_THEMES).filter((id) => id !== "violet" && id !== "mono")])
    expect(composed[1].tokens).toBeDefined()
  })

  it("is the built-in list without an organisation", () => {
    expect(ids(composeThemes(COLOR_THEMES, null))).toEqual(ids(COLOR_THEMES))
  })

  const sameInk = composeThemes(COLOR_THEMES, org({ items: [orgTheme("ink")] }))
  it.each([
    ["the stored choice", "ink", null],
    ["the organisation default", null, "ink"],
    ["the product default", null, null],
  ])("draws the organisation's ink for ink from %s", (_, stored, orgDefault) => {
    const row = pickTheme(stored, orgDefault, sameInk)
    expect(row.id).toBe("ink")
    expect(row.tokens).toBeDefined()
  })

  it("draws the organisation default for a stored built-in theme the policy hides", () => {
    const composed = composeThemes(COLOR_THEMES, org({ default: "acme", hidden: ["violet"], items: [orgTheme("acme")] }))
    expect(pickTheme("violet", "acme", composed).id).toBe("acme")
  })

  it("draws the first row when the product default is hidden and there is no organisation default", () => {
    const composed = composeThemes(COLOR_THEMES, org({ hidden: [DEFAULT_COLOR_THEME] }))
    expect(pickTheme(null, null, composed).id).toBe(composed[0].id)
    expect(composed[0].id).not.toBe(DEFAULT_COLOR_THEME)
  })

  it("draws the next one for a stored id no theme has, and the stored choice over the organisation default", () => {
    const composed = composeThemes(COLOR_THEMES, org({ default: "acme", items: [orgTheme("acme")] }))
    expect(pickTheme("from-a-later-version", "acme", composed).id).toBe("acme")
    expect(pickTheme("ink", "acme", composed).id).toBe("ink")
    expect(resolveTheme("from-a-later-version", composed)).toBeNull()
  })
})

describe("applyTheme and applyChromeColor", () => {
  it("draws an organisation theme inline and a built-in one by the attribute", () => {
    html.setAttribute(COLOR_THEME_ATTRIBUTE, "mono")
    applyTheme(orgTheme("acme"))
    expect(html.hasAttribute(COLOR_THEME_ATTRIBUTE)).toBe(false)
    expect(html.style.getPropertyValue("--dark-background")).toBe(builtinTokens("violet").dark.background)
    expect(html.style.getPropertyValue("--light-nav")).toBe(builtinTokens("violet").light.nav)

    applyTheme(getColorTheme("gruvbox"))
    expect(html.getAttribute(COLOR_THEME_ATTRIBUTE)).toBe("gruvbox")
    expect(TOKEN_NAMES.filter((name) => html.style.getPropertyValue(`--dark-${name}`) !== "")).toEqual([])

    applyTheme(getColorTheme(DEFAULT_COLOR_THEME))
    expect(html.hasAttribute(COLOR_THEME_ATTRIBUTE)).toBe(false)
  })

  it("gives the browser's chrome the row's own colour", () => {
    applyChromeColor(orgTheme("acme"), "light")
    expect(document.querySelector('meta[name="theme-color"]')?.getAttribute("content")).toBe(ORG_CHROME.light)
  })
})

describe("the organisation cache", () => {
  it("reads back what was written", () => {
    const themes = org({ default: "acme", hidden: ["mono"], items: [orgTheme("acme")] })
    writeOrgCache(themes)
    expect(JSON.parse(localStorage.getItem(ORG_THEMES_KEY)!).v).toBe(1)
    expect(readOrgCache()).toEqual(themes)
    writeOrgCache(null)
    expect(localStorage.getItem(ORG_THEMES_KEY)).toBeNull()
  })

  it.each([
    ["JSON that does not parse", "{"],
    ["another format", JSON.stringify({ v: 2, default: null, hidden: [], items: [] })],
    ["a theme that fails the checks", orgCache({ items: [{ ...orgTheme("acme"), tokens: { dark: {}, light: {} } }] })],
    ["a default of another form", orgCache({ default: "Not An Id" })],
    ["a hidden entry that is not an id", orgCache({ hidden: [3 as unknown as string] })],
  ])("removes a cache with %s and reads none", (_, raw) => {
    vi.spyOn(console, "warn").mockImplementation(() => {})
    localStorage.setItem(ORG_THEMES_KEY, raw)
    expect(readOrgCache()).toBeNull()
    expect(localStorage.getItem(ORG_THEMES_KEY)).toBeNull()
  })

  it("reads none when nothing is kept", () => {
    expect(readOrgCache()).toBeNull()
    storeOrgCache({})
    expect(readOrgCache()).toEqual(org({}))
  })
})
