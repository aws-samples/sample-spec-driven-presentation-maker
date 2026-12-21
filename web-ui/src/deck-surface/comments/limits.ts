// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * The limits and the shape of a change request — the comment tool's copy of `shared/review.py`.
 *
 * No React here: the Local API route reaches this file through `@/lib/review/schema` without
 * taking the surface's components with it. The servers are the authority; the surface stops
 * the same values early. `tests/test_review_contract.py` checks the constants below against
 * the Python ones.
 */

export const MAX_COMMENTS = 100
export const MAX_TEXT_CHARS = 2000
export const MAX_NOTE_CHARS = 4000
/**
 * What a note and a comment text are stripped of, and what counts as empty — `WHITESPACE` in
 * Python (its `str.isspace` set plus U+FEFF). `trim()` alone misses U+001C-U+001F and U+0085.
 */
export const WHITESPACE = "\u0009\u000a\u000b\u000c\u000d\u001c\u001d\u001e\u001f\u0020\u0085\u00a0\u1680\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009\u200a\u2028\u2029\u202f\u205f\u3000\ufeff"

export const NAME_RE = /^[A-Z]{1,3}$/
/** `@X` mentions. No `\b`, so `@Bと` matches. */
export const MENTION_RE = /@([A-Z]{1,3})(?![A-Za-z0-9])/g

export type ReviewRect = [number, number, number, number]

export interface ReviewComment {
  name: string
  slide: string
  /** `[x, y, w, h]` in slide px. */
  rect: ReviewRect
  text: string
}

/** What the client sends; the server adds the id and the slide size. */
export interface ReviewSubmission {
  note: string | null
  comments: ReviewComment[]
}

const WHITESPACE_SET = new Set(WHITESPACE)

/** `s` without leading and trailing `WHITESPACE` (Python's `s.strip(WHITESPACE)`). */
export function stripWhitespace(s: string): string {
  let start = 0
  let end = s.length
  while (start < end && WHITESPACE_SET.has(s[start])) start++
  while (end > start && WHITESPACE_SET.has(s[end - 1])) end--
  return s.slice(start, end)
}
