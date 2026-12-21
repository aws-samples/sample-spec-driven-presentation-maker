// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * The colour theme is on <html> before the first paint: the script layout.tsx puts in <head>
 * reads the stored id and sets `data-color-theme` synchronously, and every theme it can set
 * has its values in themes.css, which is loaded with the page. The same script makes the one
 * `<meta name="theme-color">` there is, with the colour of the stored theme and brightness.
 * With the organisation's themes cached, it draws by the rules of lib/colorTheme.ts: one table
 * of cases runs through the script and through readOrgCache / composeThemes / pickTheme.
 */
import { afterEach, describe, expect, it, vi } from "vitest"
import fs from "fs"
import path from "path"
import {
  BRIGHTNESS_KEY, COLOR_THEMES, COLOR_THEME_KEY, DEFAULT_COLOR_THEME, ORG_THEMES_KEY, colorThemeScript, composeThemes,
  getColorTheme, pickTheme, readOrgCache,
} from "@/lib/colorTheme"
import { ORG_CHROME, builtinTokens, orgCache, orgTheme } from "@/test/orgThemes"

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
  html.removeAttribute("style")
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

/**
 * One case: what is stored, what the cache holds (`null`: nothing), the theme drawn, whether it
 * is an organisation theme (drawn inline from violet's values) and whether the cache stays.
 */
interface Case {
  name: string
  stored: string | null
  cache: string | null
  drawn: string
  org: boolean
  cacheStays: boolean
}

const acme = orgTheme("acme")
const CASES: Case[] = [
  { name: "organisation and built-in share an id, stored", stored: "ink", cache: orgCache({ items: [orgTheme("ink")] }), drawn: "ink", org: true, cacheStays: true },
  { name: "organisation and built-in share an id, as the organisation default", stored: null, cache: orgCache({ default: "ink", items: [orgTheme("ink")] }), drawn: "ink", org: true, cacheStays: true },
  { name: "organisation and built-in share an id, as the product default", stored: null, cache: orgCache({ items: [orgTheme("ink")] }), drawn: "ink", org: true, cacheStays: true },
  { name: "the organisation default, nothing stored", stored: null, cache: orgCache({ default: "acme", items: [acme] }), drawn: "acme", org: true, cacheStays: true },
  { name: "a stored organisation theme", stored: "acme", cache: orgCache({ items: [acme] }), drawn: "acme", org: true, cacheStays: true },
  { name: "a stored ink over the organisation default", stored: "ink", cache: orgCache({ default: "acme", items: [acme] }), drawn: "ink", org: false, cacheStays: true },
  { name: "a stored built-in the policy hides", stored: "violet", cache: orgCache({ default: "acme", hidden: ["violet"], items: [acme] }), drawn: "acme", org: true, cacheStays: true },
  { name: "the product default hidden, no organisation default", stored: null, cache: orgCache({ hidden: [DEFAULT_COLOR_THEME] }), drawn: COLOR_THEMES.find(({ id }) => id !== DEFAULT_COLOR_THEME)!.id, org: false, cacheStays: true },
  { name: "an unknown stored id (it stays stored)", stored: "from-a-later-version", cache: orgCache({ items: [acme] }), drawn: DEFAULT_COLOR_THEME, org: false, cacheStays: true },
  { name: "a broken cache", stored: "mono", cache: "{", drawn: "mono", org: false, cacheStays: false },
  { name: "a cache of another format", stored: "acme", cache: JSON.stringify({ v: 2, default: "acme", hidden: [], items: [acme] }), drawn: DEFAULT_COLOR_THEME, org: false, cacheStays: false },
  { name: "a cache with a theme missing a token", stored: "acme", cache: orgCache({ items: [{ ...acme, tokens: { ...acme.tokens, light: {} } }] }), drawn: DEFAULT_COLOR_THEME, org: false, cacheStays: false },
  { name: "a cache with a value of another form", stored: "acme", cache: orgCache({ items: [{ ...acme, tokens: { ...acme.tokens, dark: { ...acme.tokens.dark, background: "red;" } } }] }), drawn: DEFAULT_COLOR_THEME, org: false, cacheStays: false },
  { name: "a cache whose hidden id is a property of every object", stored: "constructor", cache: orgCache({ hidden: ["constructor"] }), drawn: DEFAULT_COLOR_THEME, org: false, cacheStays: true },
]

function prepare({ stored, cache }: Case) {
  localStorage.clear()
  if (stored !== null) localStorage.setItem(COLOR_THEME_KEY, stored)
  if (cache !== null) localStorage.setItem(ORG_THEMES_KEY, cache)
}

describe("the colour theme script and resolveTheme agree", () => {
  it.each(CASES)("$name", (c) => {
    vi.spyOn(console, "warn").mockImplementation(() => {})
    const violet = builtinTokens("violet")

    prepare(c)
    run()
    const scriptDrew = {
      attribute: html.getAttribute("data-color-theme"),
      background: html.style.getPropertyValue("--dark-background"),
      chrome: chromeMetas(),
      cache: localStorage.getItem(ORG_THEMES_KEY),
      stored: localStorage.getItem(COLOR_THEME_KEY),
    }

    prepare(c)
    const org = readOrgCache()
    const row = pickTheme(localStorage.getItem(COLOR_THEME_KEY), org?.default ?? null, composeThemes(COLOR_THEMES, org))
    expect({ id: row.id, org: row.tokens !== undefined }).toEqual({ id: c.drawn, org: c.org })
    expect(localStorage.getItem(ORG_THEMES_KEY) !== null).toBe(c.cacheStays)

    expect(scriptDrew).toEqual({
      attribute: c.org || c.drawn === DEFAULT_COLOR_THEME ? null : c.drawn,
      background: c.org ? violet.dark.background : "",
      chrome: [c.org ? ORG_CHROME.dark : getColorTheme(c.drawn).chrome.dark],
      cache: c.cacheStays ? c.cache : null,
      stored: c.stored,
    })
  })

  it("draws every token of an organisation theme, in both brightnesses", () => {
    localStorage.setItem(COLOR_THEME_KEY, "acme")
    localStorage.setItem(ORG_THEMES_KEY, orgCache({ items: [acme] }))
    run()
    for (const brightness of ["dark", "light"] as const) {
      for (const [name, value] of Object.entries(acme.tokens[brightness])) {
        expect(html.style.getPropertyValue(`--${brightness}-${name}`), name).toBe(value)
      }
    }
  })

  it("gives the browser's chrome the organisation theme's light colour in the light scheme", () => {
    localStorage.setItem(BRIGHTNESS_KEY, "light")
    localStorage.setItem(ORG_THEMES_KEY, orgCache({ default: "acme", items: [acme] }))
    run()
    expect(chromeMetas()).toEqual([ORG_CHROME.light])
  })
})
