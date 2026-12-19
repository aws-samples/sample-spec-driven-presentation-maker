// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * Colours come from tokens: the palette is src/app/tokens.css, and globals.css hands it to
 * Tailwind. A component names a role (`text-danger-text`, `var(--state-error)`), so a theme
 * changes the palette alone. The sites that keep a colour of their own are listed, each with
 * its reason, in fixed-colours.ts; this test reads the sources and fails on any other.
 *
 * A color-mix() interpolates in oklab. In a space with a hue angle a colour that has no hue
 * (a grey, `transparent`) takes hue 0, so a mix of greys came out pink.
 */
import { describe, expect, it } from "vitest"
import fs from "fs"
import path from "path"
import ts from "typescript"
import { FIXED_COLOURS } from "./fixed-colours"

const SRC = path.resolve(process.cwd(), "src")
const GLOBALS_CSS = "app/globals.css"

// Upstream primitives, tests and their helpers, and the code that runs on the server only.
const SKIPPED = [/^components\/ui\//, /\.test\.[^/]+$/, /^test\//, /^lib\/local\//, /^app\/api\//, /^proxy\.ts$/]

const PALETTE =
  "red|orange|amber|yellow|lime|green|emerald|teal|cyan|sky|blue|indigo|violet|purple|fuchsia|pink|rose|slate|gray|zinc|neutral|stone"
const PROPERTY =
  "text|bg|border|ring|ring-offset|outline|fill|stroke|from|via|to|shadow|divide|decoration|caret|accent|placeholder"
// The part of a class that names a Tailwind colour: a property, a side if any, then a palette
// name with its shade, or black or white. (No example: Tailwind reads this file as a source too,
// and would build the class.)
const UTILITY = new RegExp(
  `(?<![A-Za-z0-9_])(?:${PROPERTY})(?:-[trblxyse])?-(?:(?:${PALETTE})-(?:50|[1-9]00|950)|black|white)(?![\\w-])`,
  "g",
)
const HEX = /(?<![\w&#])#(?:[0-9a-fA-F]{8}|[0-9a-fA-F]{6}|[0-9a-fA-F]{3,4})(?![\w-])/g
// `_` may come before it: an arbitrary value in a class writes a space as `_`.
const COLOUR_FUNCTION = /(?<![A-Za-z0-9-])(?:rgba?|hsla?|oklch|oklab|lab|lch)\(/g
const CLASS_END = /[\s"'`{}$,]/
// A color-mix() in a space with a hue angle; `_` stands for the space in an arbitrary value.
const POLAR_MIX = /color-mix\([\s_]*in[\s_]+(?:oklch|lch|hsl|hwb)(?![\w-])/g

type Finding = { line: number; token: string }

const lineAt = (text: string, index: number) => text.slice(0, index).split("\n").length

function filesUnder(dir = SRC): string[] {
  return fs.readdirSync(dir, { withFileTypes: true }).flatMap((entry) => {
    const full = path.join(dir, entry.name)
    return entry.isDirectory() ? filesUnder(full) : [path.relative(SRC, full).split(path.sep).join("/")]
  })
}

const sourceFiles = () => filesUnder().filter((file) => /\.tsx?$/.test(file) && !SKIPPED.some((skip) => skip.test(file)))

/** The text of `source` with everything but its strings, templates and JSX text blanked:
 *  a class name or a colour literal is always in one of those, and a comment never is. */
function stringsOnly(file: string, source: string): string {
  const kind = file.endsWith(".tsx") ? ts.ScriptKind.TSX : ts.ScriptKind.TS
  const tree = ts.createSourceFile(file, source, ts.ScriptTarget.Latest, true, kind)
  const out = source.replace(/[^\n]/g, " ").split("")
  const visit = (node: ts.Node) => {
    if (ts.isStringLiteralLike(node) || ts.isTemplateLiteralToken(node) || ts.isJsxText(node)) {
      for (let i = node.getStart(tree); i < node.end; i++) out[i] = source[i]
    } else {
      node.forEachChild(visit)
    }
  }
  visit(tree)
  return out.join("")
}

/** The colour literals in `text`: a hex colour, or a colour function up to its closing bracket. */
function literals(text: string, original = text): { index: number; token: string }[] {
  const found = [...text.matchAll(HEX)].map((m) => ({ index: m.index, token: m[0] }))
  for (const match of text.matchAll(COLOUR_FUNCTION)) {
    let end = match.index + match[0].length
    for (let depth = 1; depth > 0 && end < text.length && text[end] !== "\n"; end++) {
      if (text[end] === "(") depth++
      else if (text[end] === ")") depth--
    }
    found.push({ index: match.index, token: original.slice(match.index, end) })
  }
  return found
}

/** Every Tailwind colour-name class (whole, with its variants and opacity) and every colour
 *  literal in a component source. */
function sourceFindings(file: string): Finding[] {
  const source = fs.readFileSync(path.join(SRC, file), "utf-8")
  const text = stringsOnly(file, source)
  const found = literals(text, source)
  for (const match of text.matchAll(UTILITY)) {
    let start = match.index
    let end = match.index + match[0].length
    while (start > 0 && !CLASS_END.test(text[start - 1])) start--
    while (end < text.length && !CLASS_END.test(text[end])) end++
    found.push({ index: start, token: text.slice(start, end) })
  }
  return found.sort((a, b) => a.index - b.index).map(({ index, token }) => ({ line: lineAt(source, index), token }))
}

type Declaration = { line: number; key: string; value: string; literal: boolean }

/** The declarations of a stylesheet, each named `selector { property }` (an at-rule or an
 *  outer rule comes first in the selector). */
function declarations(css: string): Declaration[] {
  const text = css.replace(/\/\*[\s\S]*?\*\//g, (comment) => comment.replace(/[^\n]/g, " "))
  const out: Declaration[] = []
  const rules: string[] = []
  let start = 0
  let depth = 0
  const declare = (end: number) => {
    const chunk = text.slice(start, end)
    const colon = chunk.indexOf(":")
    if (colon < 0 || chunk.trimStart().startsWith("@")) return
    const value = chunk.slice(colon + 1)
    const first = literals(value)[0]
    out.push({
      line: lineAt(text, start + (first ? colon + 1 + first.index : chunk.length - chunk.trimStart().length)),
      key: `${rules.join(" ")} { ${chunk.slice(0, colon).trim()} }`,
      value: value.trim().replace(/\s+/g, " "),
      literal: first !== undefined,
    })
  }
  for (let i = 0; i < text.length; i++) {
    const ch = text[i]
    if (ch === "(") depth++
    else if (ch === ")") depth--
    if (depth > 0 || !"{};".includes(ch)) continue
    if (ch === "{") {
      rules.push(text.slice(start, i).trim().replace(/\s+/g, " "))
    } else {
      declare(i)
      if (ch === "}") rules.pop()
    }
    start = i + 1
  }
  return out
}

const GLOBALS = declarations(fs.readFileSync(path.join(SRC, GLOBALS_CSS), "utf-8"))

const FINDINGS = new Map<string, Finding[]>(sourceFiles().map((file) => [file, sourceFindings(file)]))
// In the stylesheet the unit is the declaration that holds a literal.
FINDINGS.set(
  GLOBALS_CSS,
  GLOBALS.filter((declaration) => declaration.literal).map(({ line, key }) => ({ line, token: key })),
)

const listed = (file: string, token: string) =>
  FIXED_COLOURS.some((entry) => entry.file === file && entry.match === token)

function unlisted(files: string[]): string[] {
  return files.flatMap((file) =>
    (FINDINGS.get(file) ?? [])
      .filter(({ token }) => !listed(file, token))
      .map(({ line, token }) => `src/${file}:${line}  ${token}`),
  )
}

const HOW_TO_FIX =
  "Use a colour token instead (src/app/tokens.css; e.g. text-danger-text, bg-success/10, var(--state-error)), " +
  "or, when the colour must stay as it is, add an entry with its reason to src/test/fixed-colours.ts."

describe("colours come from tokens", () => {
  it("no component names a Tailwind palette colour or writes a colour literal", () => {
    const found = unlisted([...FINDINGS.keys()].filter((file) => file !== GLOBALS_CSS))
    expect(found, `${HOW_TO_FIX}\n${found.join("\n")}`).toEqual([])
  })

  it("globals.css writes a colour literal only in the listed declarations", () => {
    const found = unlisted([GLOBALS_CSS])
    expect(found, `${HOW_TO_FIX}\n${found.join("\n")}`).toEqual([])
  })

  it("every listed site is still there, as many times as the list says", () => {
    const stale = FIXED_COLOURS.flatMap(({ file, match, count }) => {
      const times = (FINDINGS.get(file) ?? []).filter(({ token }) => token === match).length
      return times === count ? [] : [`src/${file}  ${match}: listed ${count} time(s), found ${times}`]
    })
    expect(stale, `Update src/test/fixed-colours.ts: remove what is gone, do not widen what stays.\n${stale.join("\n")}`).toEqual([])
  })

  it("no site is listed twice", () => {
    const keys = FIXED_COLOURS.map(({ file, match }) => `${file}  ${match}`)
    expect(keys.filter((key, i) => keys.indexOf(key) !== i)).toEqual([])
  })

  it("a tooltip reads the inverse pair through the primitive's bg-primary", () => {
    const tooltip = new Map(
      GLOBALS.filter(({ key }) => key.startsWith('[data-slot="tooltip-content"] {')).map(({ key, value }) => [key, value]),
    )
    expect(tooltip.get('[data-slot="tooltip-content"] { --primary }')).toBe("var(--inverse)")
    expect(tooltip.get('[data-slot="tooltip-content"] { --primary-foreground }')).toBe("var(--inverse-foreground)")
  })

  it("a theme block declares its color-mix() values last, after every colour literal", () => {
    // Lightning CSS (the build) ends a rule's lab() form at its first color-mix(): a literal
    // declared from there on is served as 8-bit hex only.
    const late = [":root", '[data-theme="light"]'].flatMap((rule) => {
      const block = GLOBALS.filter(({ key }) => key.startsWith(`${rule} {`))
      const firstMix = block.findIndex(({ value }) => value.includes("color-mix("))
      const fromMix = firstMix < 0 ? [] : block.slice(firstMix)
      return fromMix.filter(({ literal }) => literal).map(({ line, key }) => `src/${GLOBALS_CSS}:${line}  ${key}`)
    })
    const why =
      "A colour literal declared after a color-mix() in the same rule loses its lab() form in the build, " +
      "so a shadow's or a gradient's alpha rounds one level off. Keep the color-mix() declarations the last of the rule."
    expect(late, `${why}\n${late.join("\n")}`).toEqual([])
  })

  it("no color-mix() interpolates in a space with a hue angle", () => {
    // Every source, the upstream primitives and the tests included: the rule has no exception.
    const found = filesUnder()
      .filter((file) => /\.(?:tsx?|css)$/.test(file))
      .flatMap((file) => {
        const text = fs.readFileSync(path.join(SRC, file), "utf-8")
        return [...text.matchAll(POLAR_MIX)].map((match) => `src/${file}:${lineAt(text, match.index)}  ${match[0]}`)
      })
    const why =
      "In oklch, lch, hsl and hwb a colour with no hue (a grey, or transparent) lands on hue 0, " +
      "so a mix of greys comes out pink. Write `color-mix(in oklab, …)`: it has no hue to lose."
    expect(found, `${why}\n${found.join("\n")}`).toEqual([])
  })
})
