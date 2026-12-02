// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * The guide frontmatter grammar, as sdpm.knowledge.reference.guide_meta states it.
 *
 * The engine stays the authority: `build_collection` parses every guide again when it is
 * listed and reports an invalid one under the same category names. This mirror exists so
 * the author hears the problem while the editor is still open, instead of saving a file
 * that is silently in no hand-over. A guide with a tag no role reads, or with no
 * description, reaches nobody — and nothing else in the UI says so at save time.
 *
 * Kept in step with the Python side by tests/test_guide_meta.py.
 */

/** sdpm.knowledge.reference.TAGS — the only tag values a guide may carry. */
export const GUIDE_TAGS = [
  "orchestrator",
  "composer",
  "composer-pptx",
  "composer-html",
  "style",
  "translate",
  "management",
] as const

/** sdpm.knowledge.reference.GUIDE_DESCRIPTION_MAX. */
export const GUIDE_DESCRIPTION_MAX = 400

/** sdpm.knowledge.reference.GUIDE_MAX_BYTES. */
export const GUIDE_MAX_BYTES = 24_000

/** sdpm.knowledge.reference._GUIDE_KEYS. */
const GUIDE_KEYS = ["description", "tags"]

const FM_KEY = /^([A-Za-z_][A-Za-z0-9_-]*):(.*)$/

/**
 * Every boundary Python's `str.splitlines` breaks on, which is what the engine parses with.
 *
 * `/\r?\n/` left a CR-only file as one unsplit line, so a guide Python reads fine was refused
 * as `frontmatter`. The exotic ones (VT, FF, the information separators, NEL, LS, PS) are here
 * for the same reason the UTF-8 guard in `_guide_text` exists: a guides directory collects
 * whatever a half-finished save or a foreign editor leaves in it, and the two sides have to
 * agree about it or one of them lies to the author.
 */
const LINE_BOUNDARY = /\r\n|[\n\r\v\f\u001c\u001d\u001e\u0085\u2028\u2029]/

/** Characters, as Python's `len` counts them — not UTF-16 units, which double an emoji. */
export const codePoints = (value: string): number => [...value].length

/** Leading and trailing quotes, all of them, as Python's `strip('"')` removes them. */
const unquoteAll = (value: string): string => value.replace(/^"+|"+$/g, "")

type Entries = Record<string, string | string[]>

/**
 * Frontmatter entries and nothing else, or `"frontmatter"` when the block is outside the
 * grammar: missing, unterminated, commented, indented, duplicated, or carrying a null
 * value. The body is not returned — only the engine reads a guide's text.
 */
function parseFrontmatter(text: string): Entries | "frontmatter" {
  const lines = text.split(LINE_BOUNDARY)
  if (lines.length === 0 || lines[0].trim() !== "---") return "frontmatter"
  const close = lines.findIndex((line, i) => i > 0 && line.trim() === "---")
  if (close < 0) return "frontmatter"

  const entries: Entries = {}
  let sequence: string[] | null = null
  for (const raw of lines.slice(1, close)) {
    if (!raw.trim()) continue
    if (raw.trimStart().startsWith("- ")) {
      if (sequence === null) return "frontmatter"
      sequence.push(unquoteAll(raw.trimStart().slice(2).trim()))
      continue
    }
    // Indented and not a sequence item: a nested map or a folded scalar.
    if (raw !== raw.trimStart()) return "frontmatter"
    const match = FM_KEY.exec(raw)
    if (match === null) return "frontmatter" // a comment, a bare word, anything not `key: value`
    const key = match[1]
    const value = match[2].trim()
    if (key in entries) return "frontmatter" // duplicate key
    if (value) {
      sequence = null
      entries[key] = value
    } else if (key === "tags") {
      sequence = []
      entries[key] = sequence
    } else {
      return "frontmatter" // a null value
    }
  }
  return entries
}

/** Tag values from a flow or block sequence, or `null` when the value is neither. */
function parseTags(raw: string | string[]): string[] | null {
  if (Array.isArray(raw)) return raw
  if (raw.startsWith("[") && raw.endsWith("]")) {
    const inner = raw.slice(1, -1).trim()
    return inner ? inner.split(",").map((item) => unquoteAll(item.trim())) : []
  }
  return null
}

/** `guide_meta`'s `description.strip('"').strip()` — quotes first, then whitespace. */
const unquote = (value: string) => unquoteAll(value).trim()

/**
 * The category under which this guide text is invalid, or `null` when it is valid.
 *
 * Names the first failed check in `guide_meta`'s order — `frontmatter`, `unknown-key`,
 * `description`, `tags`, `tag-value`, `size` — so an author gets one actionable cause.
 * The name check is the caller's: `isGuideName` already runs before this.
 */
export function guideProblem(text: string): string | null {
  const entries = parseFrontmatter(text)
  if (entries === "frontmatter") return "frontmatter"

  if (Object.keys(entries).some((key) => !GUIDE_KEYS.includes(key))) return "unknown-key"

  const description = entries.description
  if (typeof description !== "string" || !unquote(description)) return "description"
  if (codePoints(unquote(description)) > GUIDE_DESCRIPTION_MAX) return "description"

  const rawTags = entries.tags
  if (rawTags === undefined) return "tags"
  const tags = parseTags(rawTags)
  if (!tags || tags.length === 0) return "tags"
  if (tags.some((tag) => !(GUIDE_TAGS as readonly string[]).includes(tag))) return "tag-value"

  if (new TextEncoder().encode(text).length > GUIDE_MAX_BYTES) return "size"

  return null
}

/** What to tell the author about `category`, in the terms the guide surface uses. */
export function guideProblemMessage(category: string): string {
  switch (category) {
    case "frontmatter":
      return "a guide opens with a --- block of `description:` and `tags:` lines, closed by a second ---"
    case "unknown-key":
      return `a guide's frontmatter carries ${GUIDE_KEYS.join(" and ")}, and nothing else`
    case "description":
      return `description is what a role reads to decide whether to open this guide: one non-empty line, at most ${GUIDE_DESCRIPTION_MAX} characters`
    case "tags":
      return `tags decide which roles are handed this guide; without one it reaches nobody. Pick from: ${GUIDE_TAGS.join(", ")}`
    case "tag-value":
      return `a tag no role reads reaches nobody. Pick from: ${GUIDE_TAGS.join(", ")}`
    case "size":
      return `a guide is read whole, so it has to fit one result: at most ${GUIDE_MAX_BYTES} bytes`
    default:
      return category
  }
}
