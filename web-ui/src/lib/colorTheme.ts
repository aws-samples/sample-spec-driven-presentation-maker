// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * The colour theme: which set of token values the page draws with. Brightness (light / dark)
 * is a separate setting, kept by next-themes.
 *
 * The themes and their values are generated (`make tokens`): themes.generated.json lists them,
 * app/tokens.css holds the default theme and app/themes.css the others, under
 * `:root[data-color-theme="<id>"]`. The browser only picks an id; it computes no colour.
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

export function isColorTheme(id: unknown): id is string {
  return typeof id === "string" && COLOR_THEMES.some((theme) => theme.id === id)
}

export function getColorTheme(id: string): ColorTheme {
  return COLOR_THEMES.find((theme) => theme.id === id) ?? COLOR_THEMES.find((theme) => theme.id === DEFAULT_COLOR_THEME)!
}

/** Draw with `id`. The default theme is tokens.css's own `:root`, so it takes the attribute off. */
export function applyColorTheme(id: string): void {
  if (typeof document === "undefined") return
  if (isColorTheme(id) && id !== DEFAULT_COLOR_THEME) document.documentElement.setAttribute(COLOR_THEME_ATTRIBUTE, id)
  else document.documentElement.removeAttribute(COLOR_THEME_ATTRIBUTE)
}

/** `<meta name="theme-color">`: the colour the browser draws its own chrome with. */
const CHROME_META = 'meta[name="theme-color"]'

/**
 * The browser's own chrome takes the navigation's ground of `id` in `brightness`. The page owns
 * this meta (colorThemeScript makes it); it is not in the exported HTML, where React would put
 * a second one beside a first whose colour had been changed before hydration.
 */
export function applyChromeColor(id: string, brightness: Brightness): void {
  if (typeof document === "undefined") return
  let meta = document.querySelector(CHROME_META)
  if (!meta) {
    meta = document.createElement("meta")
    meta.setAttribute("name", "theme-color")
    document.head.appendChild(meta)
  }
  meta.setAttribute("content", getColorTheme(id).chrome[brightness])
}

// The ids and the chrome colours are written into a script: only the form a theme id and a
// colour of the list can have gets there. Per id: [dark, light].
const SCRIPT_CHROME: Record<string, [string, string]> = Object.fromEntries(
  COLOR_THEMES.filter(
    ({ id, chrome }) => /^[a-z][a-z0-9-]{0,31}$/.test(id) && [chrome.dark, chrome.light].every((c) => /^#[0-9a-f]{6}$/.test(c)),
  ).map(({ id, chrome }) => [id, [chrome.dark, chrome.light]]),
)

/**
 * Runs in <head>, before the first paint: a stored theme is on <html> when the body is drawn,
 * and the browser's own chrome has the colour of the stored theme and brightness (the default
 * theme in the dark scheme when nothing is stored or the storage cannot be read). The brightness
 * is read the way next-themes resolves it; ThemeChromeSync follows later changes.
 */
export const colorThemeScript = `(function(){var k=${JSON.stringify(SCRIPT_CHROME)},d=${JSON.stringify(DEFAULT_COLOR_THEME)},c=d,b=${JSON.stringify(DEFAULT_BRIGHTNESS)};try{var s=localStorage.getItem(${JSON.stringify(COLOR_THEME_KEY)});if(Object.prototype.hasOwnProperty.call(k,s))c=s;b=localStorage.getItem(${JSON.stringify(BRIGHTNESS_KEY)})||b}catch(e){}try{if(c!==d)document.documentElement.setAttribute(${JSON.stringify(COLOR_THEME_ATTRIBUTE)},c);if(b==="system")b=matchMedia("(prefers-color-scheme: dark)").matches?"dark":"light";var m=document.querySelector(${JSON.stringify(CHROME_META)});if(!m){m=document.createElement("meta");m.setAttribute("name","theme-color");document.head.appendChild(m)}m.setAttribute("content",k[c][b==="light"?1:0])}catch(e){}})()`
