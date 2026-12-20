// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * The deck surface is written in one scale of type, the same wherever it is drawn:
 *
 *   11 px `text-[11px]` (badges, counts) · 12 px `text-xs` (supporting) · 14 px `text-sm`
 *   (everything read) · 15 px `text-[15px]` (an outline's claim) · 16 px `text-base` ·
 *   20 px `text-xl` (a document's title)
 *
 * and three weights: `font-normal`, `font-medium`, `font-semibold`; a comment's name is bold
 * (`font-bold`, 700, as in the mock that was approved), in the files that draw one. Sizes are Tailwind classes
 * (rem), never a `font-size` in CSS, so the Web UI's text scale and a view's root size reach
 * them. This test reads the surface's sources and fails on anything else. The sites that keep
 * another value are listed below, each with its reason, as the fixed colours are.
 */

import { describe, expect, it } from "vitest"
import { SURFACE_COLOURS } from "./tokens"
import { lineAt, surfaceSources, withoutComments } from "./testing/sources"

const SIZES = ["text-[11px]", "text-xs", "text-sm", "text-[15px]", "text-base", "text-xl"]
const WEIGHTS = ["font-normal", "font-medium", "font-semibold"]
const FAMILIES = ["font-sans", "font-mono"]
// The name on a comment (its frame, its card, the @ list, the tray) is bold; nothing else is.
const NAME_WEIGHT = "font-bold"
const NAME_FILES = ["comments/ReviewSlideLayer.tsx", "comments/ReviewCommentCard.tsx", "comments/Tray.tsx"]
// `text-` classes that set no size: a colour of the surface (with an opacity), alignment, wrapping, overflow.
const TEXT_OTHER = new RegExp(
  `^text-(?:(?:${[...SURFACE_COLOURS].sort((a, b) => b.length - a.length).join("|")})(?:/\\d+)?|left|center|right|start|end|justify|wrap|nowrap|balance|pretty|ellipsis|clip)$`,
)

/**
 * Today's value, kept because the scale's value would change what is seen. Each is a decision
 * still to make; `count` is how many times `match` is in the file.
 */
const PENDING: { file: string; match: string; count: number; reason: string }[] = []

interface Finding { file: string; line: number; token: string }

const CLASS = /(?<![\w-])(text|font)-(\[[^\]\s]*\]|[\w.-]+)(?:\/[\w.[\]%-]+)?/g

function classFindings(): Finding[] {
  // tokens.ts names variables (`font-sans` is `--font-sans` there), not classes.
  return surfaceSources(".tsx", ".ts").filter(({ file }) => file !== "tokens.ts").flatMap(({ file, text }) => {
    const code = withoutComments(text)
    return [...code.matchAll(CLASS)].flatMap((match) => {
      const token = match[0]
      const ok = match[1] === "text"
        ? SIZES.includes(token) || TEXT_OTHER.test(token)
        : WEIGHTS.includes(token) || FAMILIES.includes(token) || (token === NAME_WEIGHT && NAME_FILES.includes(file))
      return ok ? [] : [{ file, line: lineAt(code, match.index), token }]
    })
  })
}

function cssFindings(): Finding[] {
  return surfaceSources(".css").flatMap(({ file, text }) => {
    const css = withoutComments(text)
    return [...css.matchAll(/(?<![\w-])(font-size|font-weight|font)\s*:/g)]
      .map((match) => ({ file, line: lineAt(css, match.index), token: match[1] }))
  })
}

const listed = ({ file, token }: Finding) => PENDING.some((entry) => entry.file === file && entry.match === token)
const show = (found: Finding[]) => found.map(({ file, line, token }) => `src/deck-surface/${file}:${line}  ${token}`)

describe("the deck surface's type scale", () => {
  const classes = classFindings()

  it("reads the surface's sources", () => {
    expect(surfaceSources(".tsx").length).toBeGreaterThan(5)
    expect(surfaceSources(".css").map(({ file }) => file)).toContain("surface.css")
  })

  it("sizes are the six of the scale, weights the three, families sans and mono", () => {
    const found = show(classes.filter((finding) => !listed(finding)))
    const how = `Sizes: ${SIZES.join(", ")}. Weights: ${WEIGHTS.join(", ")}. Families: ${FAMILIES.join(", ")}.`
    expect(found, `${how}\n${found.join("\n")}`).toEqual([])
  })

  it("the stylesheet sets no font size and no font weight", () => {
    const found = show(cssFindings())
    expect(found, `Set the size and the weight with the scale's classes on the element.\n${found.join("\n")}`).toEqual([])
  })

  it("every listed site is still there, as many times as the list says", () => {
    const stale = PENDING.flatMap(({ file, match, count }) => {
      const times = classes.filter((finding) => finding.file === file && finding.token === match).length
      return times === count ? [] : [`src/deck-surface/${file}  ${match}: listed ${count} time(s), found ${times}`]
    })
    expect(stale, `Remove what is gone from PENDING; do not widen what stays.\n${stale.join("\n")}`).toEqual([])
  })

  it("finds what it is looking for", () => {
    // The patterns on a line of each kind: a pattern that matches nothing would pass everything.
    const sample = `className="text-lg font-bold text-[13px] hover:text-foreground/70 text-human-ink font-mono text-red-500"`
    const tokens = [...sample.matchAll(CLASS)].map((match) => match[0])
    expect(tokens).toEqual(["text-lg", "font-bold", "text-[13px]", "text-foreground/70", "text-human-ink", "font-mono", "text-red-500"])
    expect(tokens.filter((token) => TEXT_OTHER.test(token))).toEqual(["text-foreground/70", "text-human-ink"])
  })
})
