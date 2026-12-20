// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * Colours come from tokens: the palette is src/app/tokens.css, and globals.css hands it to
 * Tailwind (through theme-names.css). A component names a role (`text-danger-text`,
 * `var(--state-error)`), so a theme changes the palette alone. The sites that keep a colour of
 * their own are listed, each with its reason, in fixed-colours.ts; this test reads the sources
 * and fails on any other. The stylesheets it reads are globals.css and every file globals.css
 * imports by a relative path (the deck surface's surface.css is one), the palette excepted.
 *
 * A color-mix() interpolates in oklab. In a space with a hue angle a colour that has no hue
 * (a grey, `transparent`) takes hue 0, so a mix of greys came out pink.
 */
import { describe, expect, it } from "vitest"
import fs from "fs"
import path from "path"
import ts from "typescript"
import { __unstable__loadDesignSystem } from "tailwindcss"
import { FIXED_COLOURS } from "./fixed-colours"

const SRC = path.resolve(process.cwd(), "src")
const GLOBALS_CSS = "app/globals.css"

// Upstream primitives, tests and their helpers, and the code that runs on the server only.
const SKIPPED = [/^components\/ui\//, /\.test\.[^/]+$/, /^test\//, /^lib\/local\//, /^app\/api\//, /^proxy\.ts$/]

// Tailwind's own colours (`red-500`, `black`) and the utilities that take one (`bg`, `border-bs`,
// `scrollbar-thumb`), both read from the installed Tailwind: a list copied here would not know
// the next palette or the next utility Tailwind adds.
const THEME_CSS = fs.readFileSync(path.resolve(process.cwd(), "node_modules/tailwindcss/theme.css"), "utf-8")
const TAILWIND_COLOURS = [...THEME_CSS.matchAll(/^\s*--color-([a-z]+(?:-\d+)?):/gm)].map((match) => match[1])
const SHADED = TAILWIND_COLOURS.filter((colour) => /\d$/.test(colour))
const PALETTE = TAILWIND_COLOURS.join("|")
// A utility takes a colour when Tailwind's own class list has a class of it that ends in a
// shaded colour (`border-bs-red-500`). Black and white are not asked: `font-black` is a weight.
const SHADED_CLASS = new RegExp(`^(.+)-(?:${SHADED.join("|")})$`)
const TAILWIND_CLASSES = (await __unstable__loadDesignSystem(THEME_CSS)).getClassList()
const COLOUR_UTILITIES = [...new Set(TAILWIND_CLASSES.flatMap(([name]) => name.match(SHADED_CLASS)?.[1] ?? []))]
const PROPERTY = COLOUR_UTILITIES.join("|")
// The typography plugin (`@plugin` in globals.css) colours prose from a palette named without a
// shade: `prose-slate`.
const PROSE = [...new Set(SHADED.map((colour) => colour.replace(/-\d+$/, "")))].join("|")
// The part of a class that names a Tailwind colour: a colour utility, then a palette name with
// its shade, or black or white.
const UTILITY = new RegExp(`(?<![A-Za-z0-9_])(?:(?:${PROPERTY})-(?:${PALETTE})|prose-(?:${PROSE}))(?![\\w-])`, "g")
const HEX = /(?<![\w&#])#(?:[0-9a-fA-F]{8}|[0-9a-fA-F]{6}|[0-9a-fA-F]{3,4})(?![\w-])/g
// `_` may come before it: an arbitrary value in a class writes a space as `_`.
const COLOUR_FUNCTION = /(?<![A-Za-z0-9-])(?:rgba?|hsla?|hwb|oklch|oklab|lab|lch|color)\(/g
// What reads Tailwind's own palette past the tokens: a variable of it, `theme(colors.red.500)`
// (the form of Tailwind 3, which Tailwind 4 still resolves) and its JavaScript module.
const PALETTE_VARIABLE = new RegExp(`--color-(?:${PALETTE})(?![\\w-])`, "g")
const THEME_FUNCTION = /(?<![A-Za-z0-9-])theme\([\s_]*["']?colors\./g
const PALETTE_MODULE = /tailwindcss\/colors/g
// The colours CSS knows by name. `transparent`, `currentColor` and `inherit` are not colours of
// their own and stay allowed.
const COLOUR_NAMES =
  "aliceblue|antiquewhite|aqua|aquamarine|azure|beige|bisque|black|blanchedalmond|blue|blueviolet|brown|burlywood|" +
  "cadetblue|chartreuse|chocolate|coral|cornflowerblue|cornsilk|crimson|cyan|darkblue|darkcyan|darkgoldenrod|" +
  "darkgr[ae]y|darkgreen|darkkhaki|darkmagenta|darkolivegreen|darkorange|darkorchid|darkred|darksalmon|darkseagreen|" +
  "darkslateblue|darkslategr[ae]y|darkturquoise|darkviolet|deeppink|deepskyblue|dimgr[ae]y|dodgerblue|firebrick|" +
  "floralwhite|forestgreen|fuchsia|gainsboro|ghostwhite|gold|goldenrod|gr[ae]y|green|greenyellow|honeydew|hotpink|" +
  "indianred|indigo|ivory|khaki|lavender|lavenderblush|lawngreen|lemonchiffon|lightblue|lightcoral|lightcyan|" +
  "lightgoldenrodyellow|lightgr[ae]y|lightgreen|lightpink|lightsalmon|lightseagreen|lightskyblue|lightslategr[ae]y|" +
  "lightsteelblue|lightyellow|lime|limegreen|linen|magenta|maroon|mediumaquamarine|mediumblue|mediumorchid|" +
  "mediumpurple|mediumseagreen|mediumslateblue|mediumspringgreen|mediumturquoise|mediumvioletred|midnightblue|" +
  "mintcream|mistyrose|moccasin|navajowhite|navy|oldlace|olive|olivedrab|orange|orangered|orchid|palegoldenrod|" +
  "palegreen|paleturquoise|palevioletred|papayawhip|peachpuff|peru|pink|plum|powderblue|purple|rebeccapurple|red|" +
  "rosybrown|royalblue|saddlebrown|salmon|sandybrown|seagreen|seashell|sienna|silver|skyblue|slateblue|slategr[ae]y|" +
  "snow|springgreen|steelblue|tan|teal|thistle|tomato|turquoise|violet|wheat|white|whitesmoke|yellow|yellowgreen"
const NAMED_COLOUR = new RegExp(`(?<![A-Za-z0-9-])(?:${COLOUR_NAMES})(?![A-Za-z0-9-(])`, "gi")
// A string that is a colour name and nothing else is a colour wherever it stands.
const ONLY_A_COLOUR_NAME = new RegExp(`^\\s*(?:${COLOUR_NAMES})\\s*$`, "i")
// Where a word inside a longer string is a colour and not prose: a style key, an SVG paint
// attribute or a key of the colour objects (`bg`, `glow`) in a component, a CSS property (or a
// custom property) in the stylesheet, the arbitrary value of a colour class (`bg-[navy]`) and
// the class that is a declaration of such a property (`[color:navy]`).
const COLOUR_KEY =
  /^--|^bg$|colou?r|background|border|outline|fill|stroke|filter|caret|accent|mask|shadow|glow|decoration/i
const ARBITRARY_VALUE = new RegExp(`(?<![A-Za-z0-9_])(?:${PROPERTY})-\\[[^\\]\\s]*\\]`, "g")
const ARBITRARY_PROPERTY = /(?<![\w-])\[((?:--)?[a-z][\w-]*):[^\]\s]*\]/g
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

type Found = { index: number; token: string }

const matches = (text: string, pattern: RegExp, offset = 0): Found[] =>
  [...text.matchAll(pattern)].map((m) => ({ index: offset + m.index, token: m[0] }))

/** The key a string is the value of, through `a ? "x" : "y"`, `a || "x"` and a template: the
 *  name of the JSX attribute or of the object property (a style key), or "" for any other string. */
function keyOf(node: ts.Node): string {
  let child = node
  let parent = node.parent
  while (
    ts.isConditionalExpression(parent) ||
    ts.isBinaryExpression(parent) ||
    ts.isParenthesizedExpression(parent) ||
    ts.isJsxExpression(parent) ||
    ts.isTemplateExpression(parent) ||
    ts.isTemplateSpan(parent) ||
    ts.isAsExpression(parent)
  ) {
    child = parent
    parent = parent.parent
  }
  if (ts.isJsxAttribute(parent)) return parent.name.getText()
  if (!ts.isPropertyAssignment(parent) || parent.initializer !== child) return ""
  return ts.isIdentifier(parent.name) || ts.isStringLiteralLike(parent.name) ? parent.name.text : ""
}

/** A component source read two ways: `text` is the source with everything but its strings,
 *  templates and JSX text blanked (a class name or a colour literal is always in one of those,
 *  and a comment never is); `named` is the colour names in the strings that are colour values
 *  and the strings that are a colour name alone. */
function strings(file: string, source: string): { text: string; named: Found[] } {
  const kind = file.endsWith(".tsx") ? ts.ScriptKind.TSX : ts.ScriptKind.TS
  const tree = ts.createSourceFile(file, source, ts.ScriptTarget.Latest, true, kind)
  const out = source.replace(/[^\n]/g, " ").split("")
  const named: Found[] = []
  const visit = (node: ts.Node) => {
    if (ts.isStringLiteralLike(node) || ts.isTemplateLiteralToken(node) || ts.isJsxText(node)) {
      const start = node.getStart(tree)
      for (let i = start; i < node.end; i++) out[i] = source[i]
      const onlyAName = ts.isStringLiteralLike(node) && ONLY_A_COLOUR_NAME.test(node.text)
      if (!ts.isJsxText(node) && (onlyAName || COLOUR_KEY.test(keyOf(node)))) {
        named.push(...matches(source.slice(start, node.end), NAMED_COLOUR, start))
      }
    } else {
      node.forEachChild(visit)
    }
  }
  visit(tree)
  return { text: out.join(""), named }
}

/** The colour literals in `text`: a hex colour, a variable or the module of Tailwind's palette,
 *  or a colour function (`theme(colors.…)` is one) up to its closing bracket. */
function literals(text: string, original = text): Found[] {
  const found = [...matches(text, HEX), ...matches(text, PALETTE_VARIABLE), ...matches(text, PALETTE_MODULE)]
  for (const match of [...text.matchAll(COLOUR_FUNCTION), ...text.matchAll(THEME_FUNCTION)]) {
    let end = match.index + match[0].length
    for (let depth = 1; depth > 0 && end < text.length && text[end] !== "\n"; end++) {
      if (text[end] === "(") depth++
      else if (text[end] === ")") depth--
    }
    found.push({ index: match.index, token: original.slice(match.index, end) })
  }
  return found
}

/** Every Tailwind colour-name class (whole, with its variants and opacity), every colour
 *  literal and every colour named in a class, in text that holds classes: the strings of a
 *  component, the utilities of an `@apply`. */
function classFindings(text: string, original = text): Found[] {
  const found = literals(text, original)
  for (const value of matches(text, ARBITRARY_VALUE)) found.push(...matches(value.token, NAMED_COLOUR, value.index))
  for (const match of text.matchAll(ARBITRARY_PROPERTY)) {
    if (COLOUR_KEY.test(match[1])) found.push(...matches(match[0], NAMED_COLOUR, match.index))
  }
  for (const match of text.matchAll(UTILITY)) {
    let start = match.index
    let end = match.index + match[0].length
    while (start > 0 && !CLASS_END.test(text[start - 1])) start--
    while (end < text.length && !CLASS_END.test(text[end])) end++
    found.push({ index: start, token: text.slice(start, end) })
  }
  return found
}

/** The findings of a component source: those of its classes, and every colour written by its
 *  CSS name. */
function sourceFindings(file: string): Finding[] {
  const source = fs.readFileSync(path.join(SRC, file), "utf-8")
  const { text, named } = strings(file, source)
  return [...classFindings(text, source), ...named]
    .sort((a, b) => a.index - b.index)
    .map(({ index, token }) => ({ line: lineAt(source, index), token }))
}

const withoutComments = (css: string) => css.replace(/\/\*[\s\S]*?\*\//g, (comment) => comment.replace(/[^\n]/g, " "))

/** The findings in the utilities of every `@apply` of a stylesheet: Tailwind builds them as it
 *  builds the classes of a component. */
function applied(css: string): Finding[] {
  const text = withoutComments(css)
  return matches(text, /@apply\s[^;{}]*/g).flatMap((apply) =>
    classFindings(apply.token).map(({ index, token }) => ({ line: lineAt(text, apply.index + index), token })),
  )
}

type Declaration = { line: number; key: string; value: string; literal: boolean; rule: number }

/** The declarations of a stylesheet, each named `selector { property }` (an at-rule or an
 *  outer rule comes first in the selector). `rule` tells the blocks apart: two with one selector
 *  are two rules. */
function declarations(css: string): Declaration[] {
  const text = withoutComments(css)
  const out: Declaration[] = []
  const rules: string[] = []
  const blocks: number[] = []
  let opened = 0
  let start = 0
  let depth = 0
  const declare = (end: number) => {
    const chunk = text.slice(start, end)
    const colon = chunk.indexOf(":")
    if (colon < 0 || chunk.trimStart().startsWith("@")) return
    const value = chunk.slice(colon + 1)
    // A colour name counts where the property takes a colour, and not inside a quoted string.
    const unquoted = value.replace(/"[^"]*"|'[^']*'/g, (quoted) => " ".repeat(quoted.length))
    const named = COLOUR_KEY.test(chunk.slice(0, colon).trim()) ? matches(unquoted, NAMED_COLOUR) : []
    const first = [...literals(value), ...named].sort((a, b) => a.index - b.index)[0]
    out.push({
      line: lineAt(text, start + (first ? colon + 1 + first.index : chunk.length - chunk.trimStart().length)),
      key: `${rules.join(" ")} { ${chunk.slice(0, colon).trim()} }`,
      value: value.trim().replace(/\s+/g, " "),
      literal: first !== undefined,
      rule: blocks[blocks.length - 1] ?? 0,
    })
  }
  for (let i = 0; i < text.length; i++) {
    const ch = text[i]
    if (ch === "(") depth++
    else if (ch === ")") depth--
    if (depth > 0 || !"{};".includes(ch)) continue
    if (ch === "{") {
      rules.push(text.slice(start, i).trim().replace(/\s+/g, " "))
      blocks.push(++opened)
    } else {
      declare(i)
      if (ch === "}") {
        rules.pop()
        blocks.pop()
      }
    }
    start = i + 1
  }
  return out
}

const GLOBALS_SOURCE = fs.readFileSync(path.join(SRC, GLOBALS_CSS), "utf-8")
const GLOBALS = declarations(GLOBALS_SOURCE)

// The stylesheets of the build: globals.css and what it imports by a relative path. The
// palette itself (tokens.css) is where the colours are written, so it is not read for literals.
const PALETTE_CSS = "app/tokens.css"
const IMPORTED_CSS = [...withoutComments(GLOBALS_SOURCE).matchAll(/@import\s+"(\.{1,2}\/[^"]+\.css)"/g)]
  .map((match) => path.relative(SRC, path.resolve(SRC, path.dirname(GLOBALS_CSS), match[1])).split(path.sep).join("/"))
  .filter((file) => file !== PALETTE_CSS)
const STYLESHEETS = [GLOBALS_CSS, ...IMPORTED_CSS]
const SHEETS = new Map<string, Declaration[]>(
  STYLESHEETS.map((file) => [file, file === GLOBALS_CSS ? GLOBALS : declarations(fs.readFileSync(path.join(SRC, file), "utf-8"))]),
)

const FINDINGS = new Map<string, Finding[]>(sourceFiles().map((file) => [file, sourceFindings(file)]))
// In a stylesheet the unit is the declaration that holds a literal; in an `@apply` it is the
// class, as in a component.
for (const [file, sheet] of SHEETS) {
  FINDINGS.set(
    file,
    [
      ...sheet.filter((declaration) => declaration.literal).map(({ line, key }) => ({ line, token: key })),
      ...applied(fs.readFileSync(path.join(SRC, file), "utf-8")),
    ].sort((a, b) => a.line - b.line),
  )
}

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
  "or, when the colour must stay as it is, add an entry with its reason to src/test/fixed-colours.ts. " +
  "A word that is a colour name and names something else (the id of a theme) is listed there as `not-a-colour`."

describe("colours come from tokens", () => {
  it("no component names a Tailwind palette colour, writes a colour literal or names a CSS colour", () => {
    const found = unlisted([...FINDINGS.keys()].filter((file) => !STYLESHEETS.includes(file)))
    expect(found, `${HOW_TO_FIX}\n${found.join("\n")}`).toEqual([])
  })

  it("a stylesheet writes a colour only in the listed declarations, and applies no colour class of Tailwind's palette", () => {
    const found = unlisted(STYLESHEETS)
    expect(found, `${HOW_TO_FIX}\n${found.join("\n")}`).toEqual([])
  })

  it("the stylesheets read are globals.css and the ones it imports, the surface's among them", () => {
    // A stylesheet nobody reads could hold any colour.
    expect(STYLESHEETS).toEqual(["app/globals.css", "app/theme-names.css", "deck-surface/surface.css"])
    const unread = filesUnder().filter((file) => file.endsWith(".css") && file !== PALETTE_CSS && !STYLESHEETS.includes(file))
    expect(unread, `Import it from app/globals.css, so this test reads it:\n${unread.join("\n")}`).toEqual([])
  })

  it("every listed site is still there, as many times as the list says", () => {
    const stale = FIXED_COLOURS.flatMap(({ file, match, count }) => {
      const times = (FINDINGS.get(file) ?? []).filter(({ token }) => token === match).length
      return times === count ? [] : [`src/${file}  ${match}: listed ${count} time(s), found ${times}`]
    })
    expect(stale, `Update src/test/fixed-colours.ts: remove what is gone, do not widen what stays.\n${stale.join("\n")}`).toEqual([])
  })

  it("the palette colours and the colour utilities are those of the installed Tailwind", () => {
    // An empty read would leave the class and variable patterns with nothing to find.
    expect(TAILWIND_COLOURS).toEqual(expect.arrayContaining(["red-50", "red-500", "red-950", "black", "white"]))
    expect(COLOUR_UTILITIES).toEqual(expect.arrayContaining(["bg", "text", "border", "fill", "ring"]))
  })

  it("Tailwind builds no class from the test helpers", () => {
    // The allowlist and its reasons name classes. Without this line of globals.css a class no
    // component uses would be built into the shipped CSS from the words of a test.
    expect(GLOBALS_SOURCE).toMatch(/^@source not "\.\.\/test";$/m)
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

  it("a rule declares its color-mix() custom properties last, after every colour literal", () => {
    // Lightning CSS (the build) ends a rule's lab() form at its first color-mix(): a custom
    // property's literal declared from there on is served as 8-bit hex only. Every rule is
    // read, whatever its selector: a theme block is one of them.
    const late = [...SHEETS].flatMap(([file, sheet]) => {
      const custom = new Map<number, Declaration[]>()
      for (const declaration of sheet) {
        if (!declaration.key.includes("{ --")) continue
        custom.set(declaration.rule, [...(custom.get(declaration.rule) ?? []), declaration])
      }
      return [...custom.values()].flatMap((block) => {
        const firstMix = block.findIndex(({ value }) => value.includes("color-mix("))
        const fromMix = firstMix < 0 ? [] : block.slice(firstMix)
        return fromMix.filter(({ literal }) => literal).map(({ line, key }) => `src/${file}:${line}  ${key}`)
      })
    })
    const why =
      "A custom property's colour literal declared after a color-mix() in the same rule loses its lab() form in the build, " +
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
