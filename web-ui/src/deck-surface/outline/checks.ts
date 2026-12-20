// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * Checks of an edited outline, per slide: what the panel marks on the row and lists in the
 * detail; and of the head and the chapters: what it marks under the preamble and a chapter's
 * heading. They never stop a send, and never change what was typed.
 *
 * The slug's shape is Python's `OUTLINE_SLUG` (tests/test_slug_parity.py holds the two
 * together) and the reserved names are its `RESERVED_SLUGS` (the shared fixture
 * tests/fixtures/outline_cases.json carries them to outlineCases.test.ts).
 */

import { preambleRange } from "./chapters"
import { parseOutlineDocument, type OutlineDocument, type SlideNode } from "./outlineDocument"
import type { SubItemKey } from "./outlineParser"

export const OUTLINE_SLUG_RE = /^[a-z0-9-]+$/
export const RESERVED_SLUGS: readonly string[] = ["defs", "thumbnail"]

/** A line indented under a slide that looks like `- key:` but is not one of its fields. */
const LOOKS_LIKE_SUB_ITEM = /^\s+-\s*([\w-]+):/

export type Problem =
  | { kind: "slugShape" }
  | { kind: "slugReserved" }
  | { kind: "slugTwice" }
  /** The claim is empty. */
  | { kind: "saysNothing" }
  | { kind: "subItemEmpty"; key: SubItemKey }
  /** A `- key:` line under the slide that the outline reads as text, not as a field. */
  | { kind: "readAsProse"; key: string }
  /** A line of the preamble that reading the saved outline back takes for a slide or a chapter. */
  | { kind: "readAsStructure" }
  /** A chapter heading with no title: read back, it is no chapter and its slides join the one before. */
  | { kind: "chapterUntitled" }

/** The key of the preamble's problems in `outlineProblems`; node ids never take this form. */
export const PREAMBLE = "preamble"

export function slugProblems(slug: string, slugCount: number): Problem[] {
  const problems: Problem[] = []
  if (!OUTLINE_SLUG_RE.test(slug)) problems.push({ kind: "slugShape" })
  if (RESERVED_SLUGS.includes(slug)) problems.push({ kind: "slugReserved" })
  if (slugCount > 1) problems.push({ kind: "slugTwice" })
  return problems
}

/** Each slide's problems, by node id; a slide without problems is not in the map. */
export function slideProblems(doc: OutlineDocument): Map<string, Problem[]> {
  const counts = new Map<string, number>()
  for (const node of doc.nodes) if (node.type === "slide") counts.set(node.slug, (counts.get(node.slug) ?? 0) + 1)

  const problems = new Map<string, Problem[]>()
  doc.nodes.forEach((node, index) => {
    if (node.type !== "slide") return
    const found = [...slugProblems(node.slug, counts.get(node.slug) ?? 0), ...contentProblems(node)]
    // The lines right after the slide (blank lines between them aside) that read as text.
    for (let i = index + 1; i < doc.nodes.length; i++) {
      const next = doc.nodes[i]
      if (next.type !== "prose") break
      if (next.text.trim() === "") continue
      const match = next.text.match(LOOKS_LIKE_SUB_ITEM)
      if (!match) break
      found.push({ kind: "readAsProse", key: match[1] })
    }
    if (found.length > 0) problems.set(node.id, found)
  })
  return problems
}

/**
 * Every problem of the outline: each slide's (`slideProblems`), each chapter's by its node id, and
 * the preamble's under `PREAMBLE`. Whatever has none is not in the map.
 */
export function outlineProblems(doc: OutlineDocument): Map<string, Problem[]> {
  const problems = slideProblems(doc)
  for (const node of doc.nodes) {
    if (node.type === "section" && node.title.trim() === "") problems.set(node.id, [{ kind: "chapterUntitled" }])
  }
  const { from, to } = preambleRange(doc)
  const structural = doc.nodes.slice(from, to).some((node) => {
    if (node.type !== "prose") return false
    const read = parseOutlineDocument(node.text).nodes[0]
    return read?.type === "slide" || read?.type === "section"
  })
  if (structural) problems.set(PREAMBLE, [{ kind: "readAsStructure" }])
  return problems
}

function contentProblems(node: SlideNode): Problem[] {
  const problems: Problem[] = []
  if (node.message.trim() === "") problems.push({ kind: "saysNothing" })
  const empty = new Set<SubItemKey>()
  for (const item of node.subItems) if (item.value.trim() === "") empty.add(item.key)
  for (const key of empty) problems.push({ kind: "subItemEmpty", key })
  return problems
}
