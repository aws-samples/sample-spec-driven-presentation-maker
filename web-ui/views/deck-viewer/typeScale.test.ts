// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * The deck viewer's outer part is written in the deck surface's scale of type (design §6.7):
 * sizes 11 `text-[11px]`, 12 `text-xs`, 14 `text-sm`, 15 `text-[15px]`, 16 `text-base`,
 * 20 `text-xl`; weights `font-normal`, `font-medium`, `font-semibold`; families sans and mono.
 * The same steps as src/deck-surface/typeScale.test.ts, kept apart while that file changes on
 * another branch (to be folded into it after the merges). The one size set in CSS is the
 * root's 16 px, which the surface's rem are counted from.
 */

import { describe, expect, it } from "vitest"
import { SURFACE_COLOURS } from "@/deck-surface/tokens"
import { lineAt, withoutComments } from "@/deck-surface/testing/sources"
import { viewSources } from "./testing/sources"

const SIZES = ["text-[11px]", "text-xs", "text-sm", "text-[15px]", "text-base", "text-xl"]
const WEIGHTS = ["font-normal", "font-medium", "font-semibold"]
const FAMILIES = ["font-sans", "font-mono"]
const TEXT_OTHER = new RegExp(
  `^text-(?:(?:${[...SURFACE_COLOURS].sort((a, b) => b.length - a.length).join("|")})(?:/\\d+)?|left|center|right|start|end|justify|wrap|nowrap|balance|pretty|ellipsis|clip)$`,
)
const CLASS = /(?<![\w-])(text|font)-(\[[^\]\s]*\]|[\w.-]+)(?:\/[\w.[\]%-]+)?/g

/** The sizes set in CSS on purpose: `count` times `match` in `file`. */
const IN_CSS: { file: string; match: string; count: number; reason: string }[] = [
  { file: "view.css", match: "font-size", count: 1, reason: "The view's root is 16 px whatever the host's page is: the surface is written in rem" },
]

interface Finding { file: string; line: number; token: string }

function classFindings(): Finding[] {
  return viewSources(".tsx", ".ts").flatMap(({ file, text }) => {
    const code = withoutComments(text)
    return [...code.matchAll(CLASS)].flatMap((match) => {
      const token = match[0]
      const ok = match[1] === "text"
        ? SIZES.includes(token) || TEXT_OTHER.test(token)
        : WEIGHTS.includes(token) || FAMILIES.includes(token)
      return ok ? [] : [{ file, line: lineAt(code, match.index), token }]
    })
  })
}

function cssFindings(): Finding[] {
  return viewSources(".css").flatMap(({ file, text }) => {
    const css = withoutComments(text)
    return [...css.matchAll(/(?<![\w-])(font-size|font-weight|font)\s*:/g)]
      .map((match) => ({ file, line: lineAt(css, match.index), token: match[1] }))
  })
}

const show = (found: Finding[]) => found.map(({ file, line, token }) => `views/deck-viewer/${file}:${line}  ${token}`)

describe("the deck viewer's type scale", () => {
  it("reads the view's sources", () => {
    expect(viewSources(".tsx").map(({ file }) => file)).toEqual(expect.arrayContaining(["ViewChrome.tsx", "PendingSurface.tsx"]))
    expect(viewSources(".css").map(({ file }) => file).sort()).toEqual(["host-theme.css", "view.css"])
  })

  it("sizes are the six of the scale, weights the three, families sans and mono", () => {
    const found = show(classFindings())
    expect(found, `Sizes: ${SIZES.join(", ")}. Weights: ${WEIGHTS.join(", ")}. Families: ${FAMILIES.join(", ")}.\n${found.join("\n")}`).toEqual([])
  })

  it("the stylesheets set no font size or weight but the root's", () => {
    const found = cssFindings()
    const unlisted = show(found.filter((f) => !IN_CSS.some((entry) => entry.file === f.file && entry.match === f.token)))
    expect(unlisted, `Set the size and the weight with the scale's classes on the element.\n${unlisted.join("\n")}`).toEqual([])
    const stale = IN_CSS.filter(({ file, match, count }) => found.filter((f) => f.file === file && f.token === match).length !== count)
    expect(stale).toEqual([])
  })
})
