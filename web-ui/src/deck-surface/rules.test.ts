// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * What the deck surface is written with, read from its sources:
 *
 * - colours are the names in tokens.ts, and whoever draws the surface defines every one;
 * - no `dark:` class (the scheme is the variables' business) and no viewport height (an inline
 *   view's frame is as tall as its content: the two would chase each other);
 * - words come from `deckSurface.*` in the messages, in both languages, and a word the Web UI
 *   also shows outside the surface reads the same there.
 *
 * The colours fixed on purpose are a separate list (src/test/fixed-colours.ts) and the type
 * scale a separate test (typeScale.test.ts).
 */

import { describe, expect, it } from "vitest"
import fs from "fs"
import path from "path"
import en from "../../messages/en.json"
import ja from "../../messages/ja.json"
import { SURFACE_COLOURS, SURFACE_FONTS, SURFACE_SHAPES } from "./tokens"
import { SRC, lineAt, surfaceSources, withoutComments } from "./testing/sources"

const read = (file: string) => withoutComments(fs.readFileSync(path.join(SRC, file), "utf-8")) // nosemgrep: path-join-resolve-traversal — test reads fixed files of the checkout
const GLOBALS = read("app/globals.css")
const THEME_NAMES = read("app/theme-names.css")

/** Every colour name the Web UI hands Tailwind: a class of one of these is a colour class. */
const THEME_COLOURS = [...THEME_NAMES.matchAll(/--color-([\w-]+)\s*:/g)].map((match) => match[1])
const BY_LENGTH = [...THEME_COLOURS].sort((a, b) => b.length - a.length)
const COLOUR_CLASS = new RegExp(
  `(?<![\\w-])(?:bg|text|border(?:-[trblxyse])?|ring(?:-offset)?|outline|fill|stroke|shadow|divide|decoration|caret|accent|from|via|to|placeholder)-(${BY_LENGTH.join("|")})(?![\\w-])`,
  "g",
)
const VARIABLE = /var\(\s*--([\w-]+)/g
const DARK_CLASS = /(?<![\w-])dark:[\w[\]/.:%-]+/g
const VIEWPORT_HEIGHT = /(?<![\w-])[\w:[\]/.-]*\d(?:[dsl]?vh)(?![\w-])|(?<![\w-])(?:h|min-h|max-h)-(?:screen|[dsl]vh)(?![\w-])/g
const NAMES: readonly string[] = [...SURFACE_COLOURS, ...SURFACE_FONTS, ...SURFACE_SHAPES]

const sources = surfaceSources(".tsx", ".ts", ".css").map(({ file, text }) => ({ file, text: withoutComments(text) }))
const at = (file: string, text: string, index: number, token: string) => `src/deck-surface/${file}:${lineAt(text, index)}  ${token}`

describe("the deck surface's colours", () => {
  it("reads the Web UI's colour names", () => {
    expect(THEME_COLOURS).toEqual(expect.arrayContaining(["background", "foreground-muted", "human", "border-hover"]))
  })

  it("a colour class names a colour of tokens.ts", () => {
    const found = sources.flatMap(({ file, text }) =>
      [...text.matchAll(COLOUR_CLASS)]
        .filter((match) => !(SURFACE_COLOURS as readonly string[]).includes(match[1]))
        .map((match) => at(file, text, match.index, match[0])))
    expect(found, `Use a colour listed in src/deck-surface/tokens.ts, or add the name there (every place the surface is drawn must then define it).\n${found.join("\n")}`).toEqual([])
  })

  it("a var() reads a name of tokens.ts", () => {
    const found = sources.flatMap(({ file, text }) =>
      [...text.matchAll(VARIABLE)]
        .filter((match) => !NAMES.includes(match[1]))
        .map((match) => at(file, text, match.index, `var(--${match[1]})`)))
    expect(found, `The surface reads only the names in src/deck-surface/tokens.ts.\n${found.join("\n")}`).toEqual([])
  })

  it("the Web UI defines every name the surface reads, and hands every colour to Tailwind", () => {
    const defined = (name: string) => new RegExp(`(?<![\\w-])--${name}\\s*:`).test(GLOBALS) // nosemgrep: detect-non-literal-regexp — test pattern from the fixed token names of tokens.ts
    const missing = [
      ...NAMES.filter((name) => !defined(name)).map((name) => `--${name} is not defined in app/globals.css`),
      ...SURFACE_COLOURS
        .filter((name) => !new RegExp(`--color-${name}\\s*:\\s*var\\(--${name}\\)`).test(THEME_NAMES)) // nosemgrep: detect-non-literal-regexp — test pattern from the fixed token names of tokens.ts
        .map((name) => `--color-${name}: var(--${name}) is not in app/theme-names.css`),
    ]
    expect(missing).toEqual([])
  })

  it("globals.css reads the names and the surface's stylesheet", () => {
    expect(GLOBALS).toContain('@import "./theme-names.css";')
    expect(GLOBALS).toContain('@import "../deck-surface/surface.css";')
  })

  it("no class is for the dark scheme alone, and nothing is sized by the viewport's height", () => {
    const found = sources.flatMap(({ file, text }) => [
      ...[...text.matchAll(DARK_CLASS)].map((match) => at(file, text, match.index, match[0])),
      ...[...text.matchAll(VIEWPORT_HEIGHT)].map((match) => at(file, text, match.index, match[0])),
    ])
    expect(found, found.join("\n")).toEqual([])
  })

  it("finds what it is looking for", () => {
    // The patterns on a line of each kind: a pattern that matches nothing would pass everything.
    const classes = `"bg-human/8 hover:bg-background-hover text-brand-teal border-border-hover text-xs ring-human/45 border-t-border"`
    expect([...classes.matchAll(COLOUR_CLASS)].map((match) => match[1])).toEqual(["human", "background-hover", "brand-teal", "border-hover", "human", "border"])
    expect([..."box-shadow: var(--shadow-float), 0 0 0 1px var( --border-hover)".matchAll(VARIABLE)].map((match) => match[1])).toEqual(["shadow-float", "border-hover"])
    expect([..."dark:bg-background sm:dark:text-foreground darker".matchAll(DARK_CLASS)].map((match) => match[0])).toEqual(["dark:bg-background", "dark:text-foreground"])
    expect([..."h-[50vh] max-h-screen min-h-[100dvh] height: 80svh; h-8 overflow".matchAll(VIEWPORT_HEIGHT)].map((match) => match[0]))
      .toEqual(["h-[50vh", "max-h-screen", "min-h-[100dvh", "80svh"])
  })
})

type Messages = { [key: string]: string | Messages }
const section = (messages: Messages, namespace: string): Messages | undefined =>
  namespace.split(".").reduce<Messages | undefined>((node, key) => {
    const next = node?.[key]
    return typeof next === "object" ? next : undefined
  }, messages)

describe("the deck surface's words", () => {
  const namespaces = sources.flatMap(({ file, text }) =>
    [...text.matchAll(/(?:useTranslations|getTranslations)\(\s*(["'`])([^"'`]*)\1/g)].map((match) => ({ file, namespace: match[2] })))

  it("reads only deckSurface.* from the messages", () => {
    expect(namespaces.length).toBeGreaterThan(0)
    const found = namespaces.filter(({ namespace }) => !namespace.startsWith("deckSurface.")).map(({ file, namespace }) => `src/deck-surface/${file}  ${namespace}`)
    expect(found, `The surface's words are under deckSurface in web-ui/messages.\n${found.join("\n")}`).toEqual([])
    // A translator without a namespace would reach every key.
    const bare = sources.filter(({ text }) => /(?:useTranslations|getTranslations)\(\s*\)/.test(text)).map(({ file }) => file)
    expect(bare).toEqual([])
  })

  it.each([["en", en], ["ja", ja]] as [string, Messages][])("every namespace it reads exists (%s)", (_locale, messages) => {
    const missing = [...new Set(namespaces.map(({ namespace }) => namespace))].filter((namespace) => !section(messages, namespace))
    expect(missing).toEqual([])
  })

  it.each([["en", en], ["ja", ja]] as [string, Messages][])("a word shown inside and outside the surface is the same word (%s)", (_locale, messages) => {
    // The style page's draft bar and the request card (outside) say some of what the comment tool says.
    const inside = section(messages, "deckSurface.comments") ?? {}
    const outside = section(messages, "review") ?? {}
    const shared = Object.keys(inside).filter((key) => key in outside)
    expect(shared).toEqual(expect.arrayContaining(["slide", "deleteLabel", "noComment"]))
    expect(shared.filter((key) => inside[key] !== outside[key])).toEqual([])
  })

  it.each([["en", en], ["ja", ja]] as [string, Messages][])("what is written and sent is a comment; a frame is only the rectangle on the slide (%s)", (locale, messages) => {
    const all = { ...(section(messages, "deckSurface.comments") ?? {}), ...Object.fromEntries(Object.entries(section(messages, "review") ?? {}).map(([k, v]) => [`review.${k}`, v])) }
    const frame = locale === "ja" ? /枠/ : /\bframes?\b/i
    const naming = Object.entries(all).filter(([, value]) => typeof value === "string" && frame.test(value)).map(([key]) => key)
    // Placing a frame, and showing or hiding the frames (the tray's list, the chat's draft bar): the rectangle itself.
    expect(naming.sort()).toEqual(["hideComments", "hintClick", "review.hideComments", "review.showComments", "showComments"])
  })
})
