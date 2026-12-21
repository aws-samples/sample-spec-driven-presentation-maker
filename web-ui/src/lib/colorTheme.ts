// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * The colour theme: which set of token values the page draws with. Brightness (light / dark)
 * is a separate setting, kept by next-themes.
 *
 * The built-in themes and their values are generated (`make tokens`): themes.generated.json lists
 * them, app/tokens.css holds the default theme and app/themes.css the others, under
 * `:root[data-color-theme="<id>"]`. An organisation's themes come from its pack as token tables
 * (name -> value per brightness); the browser checks each value's form and sets them inline on
 * <html>. It computes no colour.
 */
import manifest from "./themes.generated.json"

export type Brightness = "dark" | "light"

export interface ColorTheme {
  id: string
  /** Shown when the messages have no name for the id (a theme that is not bundled). */
  name: string
  kind: string
  /** The navigation's ground, for the browser's own chrome (`<meta name="theme-color">`). */
  chrome: Record<Brightness, string>
  swatch: Record<Brightness, { ground: string; nav: string; surface: string; text: string; here: string }>
}

/** One key, one value (the id), like next-themes' `theme`. */
export const COLOR_THEME_KEY = "sdpm-color-theme"
/** Where next-themes keeps the brightness ("dark", "light" or "system"), and what it is when nothing is kept. */
export const BRIGHTNESS_KEY = "theme"
export const DEFAULT_BRIGHTNESS: Brightness = "dark"
export const COLOR_THEME_ATTRIBUTE = "data-color-theme"
export const DEFAULT_COLOR_THEME: string = manifest.default
export const COLOR_THEMES: readonly ColorTheme[] = manifest.themes

/** Every token name there is: a received token table gives each one, per brightness. */
export const TOKEN_NAMES: readonly string[] = manifest.tokens
/** The form of a theme id. */
export const THEME_ID_RE = /^[a-z][a-z0-9-]{0,31}$/
// The two forms `Colour.css()` writes a token value in, and the form of a chrome or swatch colour.
const HEX_VALUE_RE = /^#[0-9a-f]{6}([0-9a-f]{2})?$/
const OKLCH_VALUE_RE = /^oklch\((0|1|0?\.[0-9]{1,4}) (0|0?\.[0-9]{1,4}) ([0-9]{1,3}(\.[0-9]{1,3})?)( \/ [0-9]{1,3}(\.[0-9]{1,2})?%)?\)$/
const COLOUR_RE = /^#[0-9a-f]{6}$/
const BRIGHTNESSES: readonly Brightness[] = ["dark", "light"]
const SWATCH_PARTS = ["ground", "nav", "surface", "text", "here"] as const

/** Where the organisation's themes are kept for the head script: `{v: 1, default, hidden, items}`. */
export const ORG_THEMES_KEY = "sdpm-org-themes"

export type TokenTable = Record<Brightness, Record<string, string>>
/** A theme drawn from its own token table (an organisation's), not from themes.css. */
export interface OrgThemeItem extends ColorTheme {
  tokens: TokenTable
}
/** The organisation's themes: its default theme, the built-in ones it hides, its own. */
export interface OrgThemes {
  default: string | null
  hidden: string[]
  items: OrgThemeItem[]
}
/** One theme of the list a user chooses from: built-in (no tokens) or the organisation's. */
export type ThemeRow = ColorTheme & { tokens?: TokenTable }
/** The part of `GET /org-pack` the themes come from. */
export interface OrgThemesView {
  pack?: unknown
  defaults?: { theme?: unknown } | null
  themes?: { hidden?: unknown; items?: unknown } | null
}

export function isColorTheme(id: unknown): id is string {
  return typeof id === "string" && COLOR_THEMES.some((theme) => theme.id === id)
}

export function getColorTheme(id: string): ColorTheme {
  return COLOR_THEMES.find((theme) => theme.id === id) ?? COLOR_THEMES.find((theme) => theme.id === DEFAULT_COLOR_THEME)!
}

/** A value of the form `Colour.css()` writes: nothing else reaches a style property. */
export function isTokenValue(value: unknown): value is string {
  return typeof value === "string" && (HEX_VALUE_RE.test(value) || OKLCH_VALUE_RE.test(value))
}

const isRecord = (value: unknown): value is Record<string, unknown> =>
  typeof value === "object" && value !== null && !Array.isArray(value)
const isThemeId = (value: unknown): value is string => typeof value === "string" && THEME_ID_RE.test(value)
const isColour = (value: unknown): value is string => typeof value === "string" && COLOUR_RE.test(value)

/** What keeps `item` from being drawn, or null when nothing does. */
function themeProblem(item: unknown): string | null {
  if (!isRecord(item)) return "not an object"
  if (!isThemeId(item.id)) return "id"
  if (typeof item.name !== "string" || typeof item.kind !== "string") return "name or kind"
  const { chrome, swatch, tokens } = item
  if (!isRecord(chrome) || !isRecord(swatch) || !isRecord(tokens)) return "chrome, swatch or tokens"
  for (const brightness of BRIGHTNESSES) {
    if (!isColour(chrome[brightness])) return `chrome.${brightness}`
    const parts = swatch[brightness]
    if (!isRecord(parts) || !SWATCH_PARTS.every((part) => isColour(parts[part]))) return `swatch.${brightness}`
    const table = tokens[brightness]
    if (!isRecord(table)) return `tokens.${brightness}`
    const missing = TOKEN_NAMES.find((name) => !isTokenValue(table[name]))
    if (missing !== undefined) return `tokens.${brightness}.${missing}`
  }
  return null
}

/**
 * `item` as a theme that can be drawn: its id has the id form, its chrome and swatch colours
 * are `#rrggbb`, and its table gives every token name a value of the checked form in both
 * brightnesses (names this build does not know are left out). Otherwise null, with a warning.
 */
export function validOrgTheme(item: unknown): OrgThemeItem | null {
  const problem = themeProblem(item)
  if (problem !== null) {
    const id = isRecord(item) && typeof item.id === "string" ? item.id : "?"
    console.warn(`The organisation theme ${JSON.stringify(id)} is left out: ${problem} is missing or has the wrong form`)
    return null
  }
  const theme = item as unknown as OrgThemeItem
  const pick = <T,>(make: (brightness: Brightness) => T) =>
    Object.fromEntries(BRIGHTNESSES.map((brightness) => [brightness, make(brightness)])) as Record<Brightness, T>
  return {
    id: theme.id,
    name: theme.name,
    kind: theme.kind,
    chrome: pick((brightness) => theme.chrome[brightness]),
    swatch: pick((brightness) => {
      const { ground, nav, surface, text, here } = theme.swatch[brightness]
      return { ground, nav, surface, text, here }
    }),
    tokens: pick((brightness) => Object.fromEntries(TOKEN_NAMES.map((name) => [name, theme.tokens[brightness][name]]))),
  }
}

/** The organisation's themes in `view`; null when no pack is there. A theme that fails the checks is left out. */
export function orgThemesFromView(view: OrgThemesView | null | undefined): OrgThemes | null {
  if (!view || !view.pack) return null
  const theme = view.defaults?.theme
  const hidden = view.themes?.hidden
  const items = view.themes?.items
  return {
    default: isThemeId(theme) ? theme : null,
    hidden: Array.isArray(hidden) ? hidden.filter(isThemeId) : [],
    items: Array.isArray(items) ? items.map(validOrgTheme).filter((item): item is OrgThemeItem => item !== null) : [],
  }
}

/**
 * The themes a user chooses from: the organisation's (in the pack's order), then the built-in
 * ones (in their order) but those with the id of an organisation theme or hidden by its policy.
 */
export function composeThemes(builtin: readonly ColorTheme[], org: OrgThemes | null): ThemeRow[] {
  if (!org) return [...builtin]
  const taken = new Set([...org.items.map(({ id }) => id), ...org.hidden])
  return [...org.items, ...builtin.filter(({ id }) => !taken.has(id))]
}

/** The row of `composed` with this id, or null. */
export function resolveTheme(id: unknown, composed: readonly ThemeRow[]): ThemeRow | null {
  if (typeof id !== "string") return null
  return composed.find((row) => row.id === id) ?? null
}

/**
 * The theme drawn: the first of the stored choice, the organisation's default and the product
 * default that is in `composed`, else its first row. The organisation's `ink` stands for `ink`.
 */
export function pickTheme(stored: string | null, orgDefault: string | null, composed: readonly ThemeRow[]): ThemeRow {
  return resolveTheme(stored, composed)
    ?? resolveTheme(orgDefault, composed)
    ?? resolveTheme(DEFAULT_COLOR_THEME, composed)
    ?? composed[0]
    ?? getColorTheme(DEFAULT_COLOR_THEME)
}

/**
 * Draw with `row`. A built-in theme is an attribute (none for the default, tokens.css's own
 * `:root`) and takes off every token value set inline; an organisation's theme takes the
 * attribute off and sets every `--dark-<name>` and `--light-<name>` inline, which wins over
 * tokens.css and themes.css.
 */
export function applyTheme(row: ThemeRow): void {
  if (typeof document === "undefined") return
  const root = document.documentElement
  for (const brightness of BRIGHTNESSES) {
    for (const name of TOKEN_NAMES) {
      const property = `--${brightness}-${name}`
      if (row.tokens) root.style.setProperty(property, row.tokens[brightness][name])
      else root.style.removeProperty(property)
    }
  }
  if (!row.tokens && isColorTheme(row.id) && row.id !== DEFAULT_COLOR_THEME) root.setAttribute(COLOR_THEME_ATTRIBUTE, row.id)
  else root.removeAttribute(COLOR_THEME_ATTRIBUTE)
}

/** The cached organisation themes in `raw`, or null when any part of it fails the checks. */
function cacheFrom(raw: string): OrgThemes | null {
  let data: unknown
  try {
    data = JSON.parse(raw)
  } catch {
    return null
  }
  if (!isRecord(data) || data.v !== 1) return null
  const { default: theme, hidden, items } = data
  if (!(theme === null || isThemeId(theme))) return null
  if (!Array.isArray(hidden) || !hidden.every(isThemeId)) return null
  if (!Array.isArray(items)) return null
  const valid = items.map(validOrgTheme)
  if (valid.some((item) => item === null)) return null
  return { default: theme, hidden, items: valid as OrgThemeItem[] }
}

/** The organisation themes last received, or null. A cache that fails the checks is removed. */
export function readOrgCache(): OrgThemes | null {
  let raw: string | null
  try {
    raw = localStorage.getItem(ORG_THEMES_KEY)
  } catch {
    return null
  }
  if (raw === null) return null
  const org = cacheFrom(raw)
  if (org === null) {
    try {
      localStorage.removeItem(ORG_THEMES_KEY)
    } catch {
      // Storage is unavailable: nothing to remove.
    }
  }
  return org
}

/** Keep `org` for the next first paint; null removes what was kept. */
export function writeOrgCache(org: OrgThemes | null): void {
  try {
    if (org === null) localStorage.removeItem(ORG_THEMES_KEY)
    else localStorage.setItem(ORG_THEMES_KEY, JSON.stringify({ v: 1, ...org }))
  } catch {
    // Storage is unavailable: the next page draws without the organisation's themes until they arrive.
  }
}

/** `<meta name="theme-color">`: the colour the browser draws its own chrome with. */
const CHROME_META = 'meta[name="theme-color"]'

/**
 * The browser's own chrome takes the navigation's ground of `row` in `brightness`. The page owns
 * this meta (colorThemeScript makes it); it is not in the exported HTML, where React would put
 * a second one beside a first whose colour had been changed before hydration.
 */
export function applyChromeColor(row: ThemeRow, brightness: Brightness): void {
  if (typeof document === "undefined") return
  let meta = document.querySelector(CHROME_META)
  if (!meta) {
    meta = document.createElement("meta")
    meta.setAttribute("name", "theme-color")
    document.head.appendChild(meta)
  }
  meta.setAttribute("content", row.chrome[brightness])
}

// The ids and the chrome colours are written into a script: only the form a theme id and a
// colour of the list can have gets there. Per id: [dark, light].
const SCRIPT_CHROME: Record<string, [string, string]> = Object.fromEntries(
  COLOR_THEMES.filter(({ id, chrome }) => isThemeId(id) && isColour(chrome.dark) && isColour(chrome.light))
    .map(({ id, chrome }) => [id, [chrome.dark, chrome.light]]),
)

/**
 * Runs in <head>, before the first paint, with the rules above written out again (a script in
 * <head> cannot import them; colorThemeScript.test.ts runs both over one table of cases). It
 * reads the stored choice and the cached organisation themes (a cache that fails the checks is
 * removed and not used), composes the list, picks stored -> organisation default -> product
 * default -> first, and draws it: the attribute for a built-in theme, the token values inline
 * for an organisation's. The browser's own chrome takes that theme's colour in the stored
 * brightness (the default theme in the dark scheme when the storage cannot be read), read the
 * way next-themes resolves it; ThemeChromeSync follows later changes.
 */
export const colorThemeScript = `(function(){
var k=${JSON.stringify(SCRIPT_CHROME)},d=${JSON.stringify(DEFAULT_COLOR_THEME)},n=${JSON.stringify(TOKEN_NAMES)},q=${JSON.stringify(SWATCH_PARTS)},
I=${THEME_ID_RE},H=${HEX_VALUE_RE},O=${OKLCH_VALUE_RE},C=${COLOUR_RE},B=["dark","light"],
b=${JSON.stringify(DEFAULT_BRIGHTNESS)},s=null,r=null,o=null,c=[],i,j,x;
function id(v){return typeof v==="string"&&I.test(v)}
function col(v){return typeof v==="string"&&C.test(v)}
function ok(t){try{if(!id(t.id)||typeof t.name!=="string"||typeof t.kind!=="string")return false;for(var a=0;a<2;a++){var w=B[a];if(!col(t.chrome[w]))return false;for(var e=0;e<q.length;e++)if(!col(t.swatch[w][q[e]]))return false;for(e=0;e<n.length;e++){var v=t.tokens[w][n[e]];if(typeof v!=="string"||!(H.test(v)||O.test(v)))return false}}return true}catch(z){return false}}
function cache(v){if(!v||typeof v!=="object"||v.v!==1)return null;if(!(v.default===null||id(v.default)))return null;if(!Array.isArray(v.hidden)||!v.hidden.every(id))return null;if(!Array.isArray(v.items)||!v.items.every(ok))return null;return v}
function f(v){for(var a=0;a<c.length;a++)if(c[a].i===v)return c[a];return null}
try{s=localStorage.getItem(${JSON.stringify(COLOR_THEME_KEY)});b=localStorage.getItem(${JSON.stringify(BRIGHTNESS_KEY)})||b;r=localStorage.getItem(${JSON.stringify(ORG_THEMES_KEY)})}catch(z){}
if(r!==null){try{o=cache(JSON.parse(r))}catch(z){o=null}if(!o)try{localStorage.removeItem(${JSON.stringify(ORG_THEMES_KEY)})}catch(z){}}
var g=Object.create(null);
if(o){for(i=0;i<o.items.length;i++){x=o.items[i];g[x.id]=1;c.push({i:x.id,c:[x.chrome.dark,x.chrome.light],t:x.tokens})}for(i=0;i<o.hidden.length;i++)g[o.hidden[i]]=1}
for(x in k)if(Object.prototype.hasOwnProperty.call(k,x)&&!g[x])c.push({i:x,c:k[x]});
var w=f(s)||(o&&f(o.default))||f(d)||c[0]||{i:d,c:k[d]};
try{var el=document.documentElement;if(w.t){for(i=0;i<2;i++)for(j=0;j<n.length;j++)el.style.setProperty("--"+B[i]+"-"+n[j],w.t[B[i]][n[j]])}else if(w.i!==d)el.setAttribute(${JSON.stringify(COLOR_THEME_ATTRIBUTE)},w.i);if(b==="system")b=matchMedia("(prefers-color-scheme: dark)").matches?"dark":"light";var m=document.querySelector(${JSON.stringify(CHROME_META)});if(!m){m=document.createElement("meta");m.setAttribute("name","theme-color");document.head.appendChild(m)}m.setAttribute("content",w.c[b==="light"?1:0])}catch(z){}
})()`
