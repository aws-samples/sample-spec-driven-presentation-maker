// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * Organisation themes for the colour theme tests: a theme item is a built-in theme's token
 * table (read from tokens.css / themes.css, the values `Colour.css()` wrote) under another id
 * and chrome colour, so a test can tell from `--dark-background` and the meta which one is drawn.
 *
 *   orgTheme("acme")                       // violet's values, chrome #102030 / #405060
 *   orgCache({ default: "acme", items: [orgTheme("acme")] })   // the localStorage value
 *   orgView({ default: "acme", items: [orgTheme("acme")] })    // a GET /org-pack answer
 */
import fs from "fs"
import path from "path"
import { ORG_THEMES_KEY, getColorTheme, type OrgThemeItem, type TokenTable } from "@/lib/colorTheme"

const read = (file: string) => fs.readFileSync(path.resolve(process.cwd(), "src/app", file), "utf-8") // nosemgrep: path-join-resolve-traversal — test reads the two generated stylesheets named here

/** Every `--dark-*` / `--light-*` value of one rule, per brightness. */
function rule(css: string, selector: string): TokenTable {
  const start = css.indexOf(`${selector} {`)
  if (start < 0) throw new Error(`no rule ${selector}`)
  const body = css.slice(css.indexOf("{", start) + 1, css.indexOf("}", start))
  const table: TokenTable = { dark: {}, light: {} }
  for (const [, brightness, name, value] of body.matchAll(/--(dark|light)-([a-z0-9-]+):\s*([^;]+);/g)) {
    table[brightness as "dark" | "light"][name] = value.trim()
  }
  return table
}

/** The token table of a built-in theme, as the stylesheets give it. */
export function builtinTokens(id: string): TokenTable {
  return id === "ink" ? rule(read("tokens.css"), ":root") : rule(read("themes.css"), `:root[data-color-theme="${id}"]`)
}

export const ORG_CHROME = { dark: "#102030", light: "#405060" }

/** An organisation theme `id` with the values of the built-in theme `from`. */
export function orgTheme(id: string, { from = "violet", name = `Org ${id}` }: { from?: string; name?: string } = {}): OrgThemeItem {
  // A copy: a test that spoils the item must not change the manifest's theme.
  const swatch = structuredClone(getColorTheme(from).swatch)
  return { id, name, kind: "org", chrome: { ...ORG_CHROME }, swatch, tokens: builtinTokens(from) }
}

interface OrgParts {
  default?: string | null
  hidden?: string[]
  items?: unknown[]
}

/** The value the head script and readOrgCache read. */
export function orgCache({ default: theme = null, hidden = [], items = [] }: OrgParts): string {
  return JSON.stringify({ v: 1, default: theme, hidden, items })
}

export function storeOrgCache(parts: OrgParts): void {
  localStorage.setItem(ORG_THEMES_KEY, orgCache(parts))
}

/** A `GET /org-pack` answer with a pack. */
export function orgView({ default: theme = null, hidden = [], items = [] }: OrgParts) {
  return {
    pack: { name: "Acme Test", version: "2026.12.21", description: null },
    defaults: { style: null, template: null, theme },
    themes: { hidden, items },
  }
}
