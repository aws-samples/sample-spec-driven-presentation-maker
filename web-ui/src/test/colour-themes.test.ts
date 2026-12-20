// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * The navigation is a scope (`.header-glass`): inside it the ordinary role names point at the
 * navigation's values. What opens from it and floats over the page carries `.page-scope`, which
 * points the same names back at the page's values. A name re-pointed by one and not restored
 * by the other would draw a menu in the navigation's colours.
 */
import { describe, expect, it } from "vitest"
import fs from "fs"
import path from "path"
import manifest from "../lib/themes.generated.json"

const css = fs
  .readFileSync(path.resolve(process.cwd(), "src/app/globals.css"), "utf-8")
  .replace(/\/\*[\s\S]*?\*\//g, "")
// The names Tailwind gives the colours: globals.css imports them from theme-names.css.
const themeNames = fs.readFileSync(path.resolve(process.cwd(), "src/app/theme-names.css"), "utf-8")

/** The custom properties a rule declares, name → value. */
function customProperties(selector: string): Map<string, string> {
  const start = css.indexOf(`\n${selector} {`)
  expect(start, `globals.css has no rule "${selector}"`).toBeGreaterThanOrEqual(0)
  const body = css.slice(css.indexOf("{", start) + 1, css.indexOf("}", start))
  return new Map([...body.matchAll(/(--[\w-]+)\s*:\s*([^;]+);/g)].map((m) => [m[1], m[2].trim()]))
}

/** The declarations of a rule, property → value. */
function declarations(selector: string): Map<string, string> {
  const start = css.indexOf(`\n${selector} {`)
  expect(start, `globals.css has no rule "${selector}"`).toBeGreaterThanOrEqual(0)
  const body = css.slice(css.indexOf("{", start) + 1, css.indexOf("}", start))
  return new Map([...body.matchAll(/([\w-]+)\s*:\s*([^;]+);/g)].map((m) => [m[1], m[2].trim()]))
}

const nav = customProperties(".header-glass")
const page = { dark: customProperties(".page-scope"), light: customProperties('[data-theme="light"] .page-scope') }

describe("the navigation scope", () => {
  it("re-points role names at the navigation's values", () => {
    expect(nav.size).toBeGreaterThan(0)
    for (const [name, value] of nav) expect(value, name).toMatch(/^var\(--nav(-[\w-]+)?\)$/)
  })

  it.each(["dark", "light"] as const)("is undone by .page-scope, name for name, in the %s scheme", (scheme) => {
    expect([...page[scheme].keys()].sort()).toEqual([...nav.keys()].sort())
  })

  it.each(["dark", "light"] as const)(".page-scope reads the page's %s tokens", (scheme) => {
    for (const [name, value] of page[scheme]) {
      const token = name === "--mark-frame" ? "foreground" : name.slice(2)
      expect(value, name).toBe(`var(--${scheme}-${token})`)
    }
  })

  it("the user menu, which floats over the page, is a page scope", () => {
    const shell = fs.readFileSync(path.resolve(process.cwd(), "src/components/AppShell.tsx"), "utf-8")
    expect(shell).toMatch(/role="menu"[\s\S]{0,200}className=\{`page-scope /)
  })
})

/**
 * Inside the navigation a text colour reads the navigation's value only when its token is one
 * the scope re-points (or a `nav-*` token). Any other (`here-text`, `muted-foreground`,
 * `danger-text`, ...) has no navigation value and would draw the page's colour on the
 * navigation's ground. What floats over the page from the navigation is a `.page-scope` and
 * reads the page's values, so it is left out.
 */
describe("text colours in the navigation", () => {
  // Tailwind colour name → the custom properties it reads (@theme inline, in theme-names.css).
  const colours = new Map(
    [...`${css}\n${themeNames}`.matchAll(/--color-([\w-]+):\s*([^;]+);/g)].map((m) => [m[1], [...m[2].matchAll(/var\(--([\w-]+)\)/g)].map((v) => v[1])]),
  )
  const navValue = (token: string) => nav.has(`--${token}`) || token.startsWith("nav-")

  /** The markup inside `<header className="header-glass …">`, each `.page-scope` element cut out. */
  function navigationMarkup(source: string): string {
    let header = source.slice(source.indexOf("<header"), source.indexOf("</header>"))
    for (let at = header.indexOf("page-scope"); at >= 0; at = header.indexOf("page-scope")) {
      const start = header.lastIndexOf("<div", at)
      const tags = /<div\b[^>]*?\/>|<div\b|<\/div>/g
      tags.lastIndex = start
      let depth = 0
      let end = header.length
      for (let tag = tags.exec(header); tag; tag = tags.exec(header)) {
        if (tag[0].endsWith("/>")) continue
        depth += tag[0] === "</div>" ? -1 : 1
        if (depth === 0) {
          end = tags.lastIndex
          break
        }
      }
      header = header.slice(0, start) + header.slice(end)
    }
    return header
  }

  /** The text colour classes in ``markup`` whose token has no navigation value. */
  function pageOnly(markup: string): string[] {
    return [...markup.matchAll(/(?:^|[\s"'`:])text-([a-z][\w-]*?)(?:\/\d+)?(?=[\s"'`]|$)/g)]
      .filter((m) => colours.get(m[1])?.some((token) => !navValue(token)))
      .map((m) => `text-${m[1]}`)
  }

  it("finds a page-only colour in the navigation and skips a page scope", () => {
    expect(pageOnly(navigationMarkup('<header className="header-glass"><span className="text-here-text" /></header>'))).toEqual([
      "text-here-text",
    ])
    const scoped = '<header className="header-glass"><div className="page-scope"><div /><div className="text-danger-text"></div></div><p className="hover:text-muted-foreground"></p></header>'
    expect(pageOnly(navigationMarkup(scoped))).toEqual(["text-muted-foreground"])
  })

  it("AppShell's navigation draws text only in colours the scope gives a navigation value", () => {
    const shell = fs.readFileSync(path.resolve(process.cwd(), "src/components/AppShell.tsx"), "utf-8")
    const markup = navigationMarkup(shell)
    expect(markup).toContain("header-glass")
    expect(markup).not.toContain("page-scope")
    expect(markup).toMatch(/text-foreground-muted/)
    expect(pageOnly(markup)).toEqual([])
  })
})

/**
 * Two places draw an agent colour as small words, each on a tint. The words have a token of
 * their own (`agent-*-text`), and the themes' check measures it on that tint over the grounds
 * under it: `word_grounds` in sdpm/sdpm/knowledge/themes/derive.py states the same tints, shares
 * and grounds as these rules. Change one and the other has to follow.
 */
describe("an agent colour as small words", () => {
  it("inline code reads agent-content-text on 6% of the text colour", () => {
    expect(declarations(".prose.prose-invert").get("--tw-prose-code")).toBe("var(--agent-content-text)")
    expect(declarations(".prose.prose-invert code:not(pre code)").get("background")).toBe(
      "color-mix(in oklab, var(--foreground) 6%, transparent)",
    )
  })

  it("the hearing card's badge reads agent-data-text on 16% of agent-data", () => {
    const badge = declarations(".hearing-rec")
    expect(badge.get("color")).toBe("var(--agent-data-text)")
    expect(badge.get("background")).toBe("color-mix(in oklab, var(--agent-data) 16%, transparent)")
  })

  it("the badge is on an option row, and a chosen row is the card with a tenth of here", () => {
    expect(declarations(".hearing-row").get("background")).toBe("var(--hearing-option)")
    expect(declarations('.hearing-row[aria-checked="true"]').get("background")).toBe(
      "color-mix(in oklab, var(--here) 10%, var(--hearing-card))",
    )
    expect(customProperties(":root").get("--hearing-card")).toBe("var(--muted)")
    expect(customProperties('[data-theme="light"]').get("--hearing-card")).toBe("var(--card)")
  })
})

/**
 * "Here" drawn as small words on a tint of "here" (a soft button, its badge, a text button
 * under the pointer) reads `here-text`, which the themes' check measures on the bare grounds,
 * on `here-soft` and on the strongest tint in use (`WORD_TINTS` in
 * sdpm/sdpm/knowledge/themes/derive.py, written by `make tokens` into themes.generated.json as
 * `wordTints`). A class that lays a stronger tint under these words, or draws the bare "here"
 * as words on a tint, is outside what the check measures.
 */
const src = path.resolve(process.cwd(), "src")
const files = (dir: string): string[] =>
  fs.readdirSync(dir, { withFileTypes: true }).flatMap((entry) => {
    const full = path.join(dir, entry.name)
    if (entry.isDirectory()) return entry.name === "ui" || entry.name === "test" ? [] : files(full)
    return /\.tsx$/.test(entry.name) && !/\.test\.tsx$/.test(entry.name) ? [full] : []
  })
const lines = files(src).flatMap((file) =>
  fs.readFileSync(file, "utf-8").split("\n").map((text, i) => ({ where: `${path.relative(src, file)}:${i + 1}`, text })),
)
const wordTints: Record<string, Record<string, number>> = manifest.wordTints

describe('"here" as words on a tint of "here"', () => {
  const HERE_TINT = wordTints["here-text"].here
  // A tint of "here" as a background, at rest or in a state: its share in percent (the soft token is under 30%).
  const tints = (text: string) =>
    [...text.matchAll(/(?:^|[\s"'`:])bg-(?:brand-teal|here)(?:-soft|\/(\d+)|\/\[(0?\.\d+)\])(?=[\s"'`]|$)/g)].map((m) =>
      m[1] ? Number(m[1]) : m[2] ? Number(m[2]) * 100 : 0,
    )
  const WORDS = /(?:^|[\s"'`])text-(?:brand-teal|here)(?:\/\d+)?(?=[\s"'`]|$)/

  it("has uses to guard", () => {
    expect(lines.filter(({ text }) => text.includes("text-here-text")).length).toBeGreaterThan(0)
  })

  it(`lays at most ${HERE_TINT}% of "here" under here-text`, () => {
    const over = lines.filter(({ text }) => text.includes("text-here-text") && tints(text).some((share) => share > HERE_TINT))
    expect(over.map(({ where }) => where)).toEqual([])
  })

  it('draws the bare "here" on a tint of "here" only as an icon', () => {
    // The navigation's icon tiles (the current item, the open Settings and user-menu buttons):
    // an icon, measured as a shape on its soft tint.
    const icons = /^components\/AppShell\.tsx:/
    const found = lines.filter(({ where, text }) => WORDS.test(text) && tints(text).length > 0 && !icons.test(where))
    expect(found.map(({ where, text }) => `${where} ${text.trim()}`)).toEqual([])
  })

  it('does not thin "here" drawn as words', () => {
    const thinned = lines.filter(({ text }) => /(?:^|[\s"'`])text-(?:brand-teal|here|here-text)\/\d+/.test(text))
    expect(thinned.map(({ where }) => where)).toEqual([])
  })

  it("globals.css hands here-text to Tailwind in both schemes", () => {
    expect(themeNames).toContain("--color-here-text: var(--here-text);")
    expect(customProperties(":root").get("--here-text")).toBe("var(--dark-here-text)")
    expect(customProperties('[data-theme="light"]').get("--here-text")).toBe("var(--light-here-text)")
  })
})

/**
 * A status's words (`danger-text`, …) on a tint of its own colour: the themes' check measures
 * them on the bare grounds and on the strongest tint in use (`wordTints`). A class on the same
 * line as the words that lays a stronger tint of that colour is outside what the check measures.
 */
describe("status words on a tint of their own colour", () => {
  const statuses = Object.entries(wordTints).filter(([words]) => words !== "here-text")
  // The share in percent of a tint of `token` as a background, at rest or in a state; 100 when bare.
  const shares = (text: string, token: string) =>
    [...text.matchAll(new RegExp(`(?:^|[\\s"'\`:])bg-${token}(?:/(\\d+)|/\\[(\\d+(?:\\.\\d+)?)%\\]|/\\[(0?\\.\\d+)\\])?(?=[\\s"'\`]|$)`, "g"))].map(
      (m) => (m[1] ? Number(m[1]) : m[2] ? Number(m[2]) : m[3] ? Number(m[3]) * 100 : 100),
    )
  const words = (text: string, token: string) => new RegExp(`(?:^|[\\s"'\`:])text-${token}(?=[\\s"'\`]|$)`).test(text)

  it("has the ceilings of the four statuses", () => {
    expect(statuses.map(([name]) => name).sort()).toEqual(["danger-text", "info-text", "success-text", "warning-text"])
  })

  it("reads a tint's share in each form a class writes it", () => {
    expect(shares("bg-danger/20 hover:bg-danger/25 bg-danger-text/[8%] bg-danger", "danger")).toEqual([20, 25, 100])
    expect(shares("bg-danger-text/[8%] focus:bg-danger-text/[0.1]", "danger-text")).toEqual([8, 10])
  })

  it.each(statuses)("lays at most the measured tint under %s", (name, ceilings) => {
    const over = lines.filter(
      ({ text }) => words(text, name) && Object.entries(ceilings).some(([tint, ceiling]) => shares(text, tint).some((share) => share > ceiling)),
    )
    expect(over.map(({ where }) => where)).toEqual([])
    const uses = lines.filter(({ text }) => words(text, name) && Object.keys(ceilings).some((tint) => shares(text, tint).length > 0))
    if (name === "danger-text") expect(uses.length).toBeGreaterThan(0)
  })
})
