// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * Tag suggestions of the import dialog: the destination's tags (`GET /assets/tags`) plus the
 * tags given in this import, matched by prefix after `normTag`. The words of the kinds
 * (`rules.kinds` and their labels) offer the kind instead of a tag; the words of the two
 * backgrounds offer the background and still work as tags. Only fixed word lists are
 * compared: nothing is inferred from a name. The normalising is for suggestions only; the
 * engine's search is unchanged.
 */
import type { TagCount } from "@/services/assetService"

/** NFKC, lowercase, katakana folded to hiragana, whitespace collapsed. */
export function normTag(text: string): string {
  return text
    .normalize("NFKC")
    .toLowerCase()
    .replace(/[\u30a1-\u30f6]/g, (c) => String.fromCharCode(c.charCodeAt(0) - 0x60))
    .replace(/\s+/g, " ")
    .trim()
}

export interface PoolTag {
  tag: string
  count: number
  /** Recency for ordering: larger is newer. */
  at: number
}

/** Import tags are newer than any stored tag. */
const IMPORT_EPOCH = 1e15

/**
 * One entry per normalised tag: counts summed, the spelling with the highest count (then the
 * newest) shown. `fromImport` counts the files of this import carrying each tag; `recent`
 * orders tags given in this import (larger is newer).
 */
export function mergeTagCounts(
  server: readonly TagCount[],
  fromImport: ReadonlyMap<string, number>,
  recent: ReadonlyMap<string, number> = new Map(),
): Map<string, PoolTag> {
  const spellings = new Map<string, Map<string, { count: number; at: number }>>()
  const add = (tag: string, count: number, at: number) => {
    const key = normTag(tag)
    if (!key) return
    const forms = spellings.get(key) ?? new Map<string, { count: number; at: number }>()
    const form = forms.get(tag) ?? { count: 0, at: 0 }
    form.count += count
    form.at = Math.max(form.at, at)
    forms.set(tag, form)
    spellings.set(key, forms)
  }
  for (const row of server) add(row.tag, row.count, Date.parse(row.lastUsed) || 0)
  for (const [tag, count] of fromImport) add(tag, count, IMPORT_EPOCH + (recent.get(normTag(tag)) ?? 0))
  const pool = new Map<string, PoolTag>()
  for (const [key, forms] of spellings) {
    let best: [string, { count: number; at: number }] | null = null
    let count = 0
    let at = 0
    for (const entry of forms) {
      count += entry[1].count
      at = Math.max(at, entry[1].at)
      if (!best || entry[1].count > best[1].count || (entry[1].count === best[1].count && entry[1].at > best[1].at)) best = entry
    }
    pool.set(key, { tag: best![0], count, at })
  }
  return pool
}

export type FixedField = "kind" | "background"

/** A kind or background value with the words that name it (the value and its label). */
export interface WordValue {
  value: string
  words: string[]
}

export interface SuggestInput {
  query: string
  pool: ReadonlyMap<string, PoolTag>
  /** Tags the field already holds. */
  have: readonly string[]
  kindWords: readonly WordValue[]
  bgWords: readonly WordValue[]
  /** Whether the value is already set on every file the field is for. */
  pressed: (field: FixedField, value: string) => boolean
  limit?: number
}

export interface Suggestions {
  /** Typing a word of exactly one kind or background value that is not set yet. */
  fixed?: { field: FixedField; value: string }
  tags: { tag: string; count: number }[]
  /** The typed text as a new tag. */
  add?: string
}

const isWord = (text: string, values: readonly WordValue[]) => {
  const key = normTag(text)
  return values.some((v) => v.words.some((w) => normTag(w) === key))
}

export function suggest({ query, pool, have, kindWords, bgWords, pressed, limit = 8 }: SuggestInput): Suggestions {
  const nq = normTag(query)
  const held = new Set(have.map(normTag))
  const tags = [...pool.entries()]
    .filter(([key, e]) => !isWord(e.tag, kindWords) && !held.has(key) && (!nq || key.startsWith(nq)))
    .map(([, e]) => e)
    .sort((a, b) => b.count - a.count || b.at - a.at || a.tag.localeCompare(b.tag))
    .slice(0, limit)
    .map((e) => ({ tag: e.tag, count: e.count }))
  const out: Suggestions = { tags }
  if (nq && !isWord(query, kindWords) && !pool.has(nq) && !held.has(nq)) out.add = query.trim()
  if (nq) {
    const hits: { field: FixedField; value: string }[] = []
    for (const [field, values] of [["kind", kindWords], ["background", bgWords]] as const) {
      for (const v of values) if (v.words.some((w) => normTag(w).startsWith(nq))) hits.push({ field, value: v.value })
    }
    if (hits.length === 1 && !pressed(hits[0].field, hits[0].value)) out.fixed = hits[0]
  }
  return out
}

/** The existing spelling of a typed tag when one matches after normalising, else the trimmed text. */
export function resolveTag(raw: string, pool: ReadonlyMap<string, PoolTag>): string {
  const text = raw.trim()
  return (text && pool.get(normTag(text))?.tag) || text
}

/** The kind or background a typed word names exactly (kind words first), or null. */
export function wordOf(
  text: string,
  kindWords: readonly WordValue[],
  bgWords: readonly WordValue[],
): { field: FixedField; value: string } | null {
  const key = normTag(text)
  if (!key) return null
  for (const [field, values] of [["kind", kindWords], ["background", bgWords]] as const) {
    const hit = values.find((v) => v.words.some((w) => normTag(w) === key))
    if (hit) return { field, value: hit.value }
  }
  return null
}
