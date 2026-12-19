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

const css = fs
  .readFileSync(path.resolve(process.cwd(), "src/app/globals.css"), "utf-8")
  .replace(/\/\*[\s\S]*?\*\//g, "")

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
