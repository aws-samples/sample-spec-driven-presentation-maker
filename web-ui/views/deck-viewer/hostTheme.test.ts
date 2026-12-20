// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * The deck viewer defines every name the deck surface reads (src/deck-surface/tokens.ts), from
 * the host's variables and the default palette the server puts into the document (tokens.css),
 * and is itself written with those names alone (design §6.9).
 */

import { describe, expect, it } from "vitest"
import fs from "fs"
import path from "path"
import { SURFACE_COLOURS, SURFACE_FONTS, SURFACE_SHAPES } from "@/deck-surface/tokens"
import { withoutComments } from "@/deck-surface/testing/sources"
import { REPO, VIEW, viewSources } from "./testing/sources"

const read = (file: string) => withoutComments(fs.readFileSync(file, "utf-8"))
const HOST_THEME = read(path.join(VIEW, "host-theme.css"))
const VIEW_CSS = read(path.join(VIEW, "view.css"))
const TOKENS = read(path.join(REPO, "sdpm/sdpm/tools/apps/views/tokens.css"))
const THEME_NAMES = read(path.join(REPO, "web-ui/src/app/theme-names.css"))

const NAMES: readonly string[] = [...SURFACE_COLOURS, ...SURFACE_FONTS, ...SURFACE_SHAPES]
/** The ground is the host's (or nothing), not a pair of the default palette: its own case below. */
const PALETTE: readonly string[] = SURFACE_COLOURS.filter((name) => name !== "deck-ground")
const declared = (css: string, name: string) => new RegExp(`(?<![\\w-])--${name}\\s*:`).test(css) // nosemgrep: detect-non-literal-regexp — test pattern from the fixed token names of tokens.ts

const SUPPORTS = HOST_THEME.indexOf("@supports")
const LIGHT_BLOCK = HOST_THEME.slice(0, SUPPORTS)
const PAIR_BLOCK = HOST_THEME.slice(SUPPORTS)

/** Every colour name the Web UI hands Tailwind: a class of one of these is a colour class. */
const THEME_COLOURS = [...THEME_NAMES.matchAll(/--color-([\w-]+)\s*:/g)].map((match) => match[1]).sort((a, b) => b.length - a.length)
const COLOUR_CLASS = new RegExp(
  `(?<![\\w-])(?:bg|text|border(?:-[trblxyse])?|ring(?:-offset)?|outline|fill|stroke|shadow|divide|decoration|caret|accent|from|via|to|placeholder)-(${THEME_COLOURS.join("|")})(?![\\w-])`,
  "g",
)

describe("the deck viewer's colours and faces", () => {
  it("defines every name the surface reads, and its ground", () => {
    const missing = NAMES.filter((name) => !declared(HOST_THEME, name) && !declared(VIEW_CSS, name))
    expect(missing, "Define these in views/deck-viewer/host-theme.css (or view.css for a face).").toEqual([])
  })

  it("gives every colour its light value first, then the light and dark pair where light-dark() works", () => {
    expect(SUPPORTS).toBeGreaterThan(0)
    const light = PALETTE.filter((name) => {
      const value = LIGHT_BLOCK.match(new RegExp(`(?<![\\w-])--${name}\\s*:([^;]+);`))?.[1] ?? "" // nosemgrep: detect-non-literal-regexp — test pattern from the fixed token names of tokens.ts
      return !value.includes(`var(--light-${name})`) || value.includes("light-dark(")
    })
    const paired = PALETTE.filter((name) => {
      const value = PAIR_BLOCK.match(new RegExp(`(?<![\\w-])--${name}\\s*:([^;]+);`))?.[1] ?? "" // nosemgrep: detect-non-literal-regexp — test pattern from the fixed token names of tokens.ts
      return !value.includes(`light-dark(var(--light-${name}), var(--dark-${name}))`)
    })
    expect({ light, paired }).toEqual({ light: [], paired: [] })
  })

  it("reads the host's variable first for the names the host context has (design §6.9)", () => {
    const HOST: Record<string, string> = {
      background: "color-background-primary", foreground: "color-text-primary", "foreground-muted": "color-text-secondary",
      border: "color-border-primary", card: "color-background-secondary", muted: "color-background-tertiary",
      primary: "color-background-inverse", "primary-foreground": "color-text-inverse", ring: "color-ring-primary",
      "danger-text": "color-text-danger",
    }
    const wrong = Object.entries(HOST).flatMap(([name, host]) => [LIGHT_BLOCK, PAIR_BLOCK]
      .filter((block) => !new RegExp(`--${name}\\s*:\\s*var\\(--${host},`).test(block))
      .map(() => `--${name} does not read --${host}`))
    expect(wrong).toEqual([])
    expect(HOST_THEME).toMatch(/--deck-ground:\s*var\(--color-background-primary,\s*transparent\)/)
    expect(HOST_THEME).toMatch(/:root\[data-theme-choice\]\s*\{\s*--deck-ground:\s*var\(--background\)/)
  })

  it("reads only the default palette's names that tokens.css declares", () => {
    const read = [...HOST_THEME.matchAll(/var\(--((?:light|dark)-[\w-]+)\)/g)].map((match) => match[1])
    expect(read.length).toBeGreaterThan(SURFACE_COLOURS.length)
    expect([...new Set(read)].filter((name) => !declared(TOKENS, name))).toEqual([])
  })

  it("its components' colour classes name colours of tokens.ts", () => {
    const found = viewSources(".tsx").flatMap(({ file, text }) => [...withoutComments(text).matchAll(COLOUR_CLASS)]
      .filter((match) => !(SURFACE_COLOURS as readonly string[]).includes(match[1]))
      .map((match) => `${file}: ${match[0]}`))
    expect(found).toEqual([])
    expect(viewSources(".tsx").length).toBeGreaterThanOrEqual(3)
  })

  it("writes no class for the dark scheme alone, and no viewport height but the full screen's", () => {
    const sources = viewSources(".ts", ".tsx", ".css").map(({ file, text }) => ({ file, text: withoutComments(text) }))
    expect(sources.flatMap(({ file, text }) => [...text.matchAll(/(?<![\w-])dark:[\w[\]/.:%-]+/g)].map((m) => `${file}: ${m[0]}`))).toEqual([])
    const heights = sources.flatMap(({ file, text }) =>
      [...text.matchAll(/(?<![\w-])[\w:[\]/.-]*\d(?:[dsl]?vh)(?![\w-])|(?<![\w-])(?:h|min-h|max-h)-(?:screen|[dsl]vh)(?![\w-])/g)]
        .map((m) => `${file}: ${m[0]}`))
    expect(heights).toEqual(["view.css: 100vh"])
    expect(VIEW_CSS).toMatch(/#root\[data-full="true"\]\s*\{\s*height:\s*100vh;?\s*\}/)
  })
})
