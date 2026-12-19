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

// The ids are written into a script: only the form a theme id can have gets there.
const SCRIPT_IDS = COLOR_THEMES.map((theme) => theme.id).filter(
  (id) => id !== DEFAULT_COLOR_THEME && /^[a-z][a-z0-9-]{0,31}$/.test(id),
)

/** Runs in <head>, before the first paint: a stored theme is on <html> when the body is drawn. */
export const colorThemeScript = `try{var c=localStorage.getItem(${JSON.stringify(COLOR_THEME_KEY)});if(${JSON.stringify(SCRIPT_IDS)}.indexOf(c)>=0)document.documentElement.setAttribute(${JSON.stringify(COLOR_THEME_ATTRIBUTE)},c)}catch(e){}`
