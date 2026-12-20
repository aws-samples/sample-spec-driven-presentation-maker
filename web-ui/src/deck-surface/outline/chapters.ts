// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * How the outline reads as chapters: the deck's title, the preamble under it, then one group
 * per `## ` chapter (with a group of no chapter first when slides come before the first one).
 *
 * A chapter's colour follows its position, six colours round and round; slides before the
 * first chapter have none (design §6.9).
 */

import type { OutlineDocument, OutlineNode, SectionNode } from "./outlineDocument"
import { parseOutline } from "./outlineParser"

export interface ChapterGroup {
  /** The chapter's section id, or `"root"` for what comes before the first chapter. */
  id: string
  section: SectionNode | null
  /** The chapter's slides and prose lines, in order (the title and preamble are not here). */
  nodes: OutlineNode[]
}

/** Where the head of the document is: the title line (null without one) and the preamble's run of prose lines. */
export interface OutlineHead {
  title: number | null
  /** Index of the first line of the preamble's run (right after the title, or 0). */
  start: number
  /** Index just past the run: the first slide or chapter, or the end. */
  end: number
}

const isBlank = (node: OutlineNode) => node.type === "prose" && node.text.trim() === ""

export function outlineHead(doc: OutlineDocument): OutlineHead {
  let title: number | null = null
  for (let i = 0; i < doc.nodes.length; i++) {
    const node = doc.nodes[i]
    if (node.type !== "prose") break
    if (/^#\s+/.test(node.text)) { title = i; break }
    if (node.text.trim() !== "") break
  }
  const start = title === null ? 0 : title + 1
  let end = start
  while (end < doc.nodes.length && doc.nodes[end].type === "prose") end++
  return { title, start, end }
}

/** The preamble's lines: the run of prose after the title, without blank lines at either end. */
export function preambleRange(doc: OutlineDocument): { from: number; to: number } {
  const { start, end } = outlineHead(doc)
  let from = start
  let to = end
  while (from < to && isBlank(doc.nodes[from])) from++
  while (to > from && isBlank(doc.nodes[to - 1])) to--
  return { from, to }
}

/** The preamble as one text (lines joined by `\n`); "" when there is none. */
export function preamble(doc: OutlineDocument): string {
  const { from, to } = preambleRange(doc)
  return doc.nodes.slice(from, to).map((node) => (node.type === "prose" ? node.text : "")).join("\n")
}

/**
 * A group of no chapter first (kept only when it has a slide or a line of text), then one per
 * chapter. The title and the preamble belong to the head, not to a group.
 */
export function chapterGroups(doc: OutlineDocument): ChapterGroup[] {
  const head = outlineHead(doc)
  const groups: ChapterGroup[] = []
  let current: ChapterGroup = { id: "root", section: null, nodes: [] }
  groups.push(current)
  doc.nodes.forEach((node, index) => {
    if (index === head.title || (index >= head.start && index < head.end)) return
    if (node.type === "section") {
      current = { id: node.id, section: node, nodes: [] }
      groups.push(current)
      return
    }
    current.nodes.push(node)
  })
  return groups.filter((group) => group.section || group.nodes.some((node) => !isBlank(node)))
}

export type ChapterColour = 1 | 2 | 3 | 4 | 5 | 6

/** The colour of the chapter at `position` (1 for the first chapter): six colours, round again. */
export function chapterColour(position: number): ChapterColour {
  return ((((position - 1) % 6) + 6) % 6 + 1) as ChapterColour
}

/** Whole class names, so that Tailwind sees each one. */
export const CHAPTER_CLASSES: Record<ChapterColour, { band: string; text: string }> = {
  1: { band: "bg-chapter-1", text: "text-chapter-1" },
  2: { band: "bg-chapter-2", text: "text-chapter-2" },
  3: { band: "bg-chapter-3", text: "text-chapter-3" },
  4: { band: "bg-chapter-4", text: "text-chapter-4" },
  5: { band: "bg-chapter-5", text: "text-chapter-5" },
  6: { band: "bg-chapter-6", text: "text-chapter-6" },
}

/** Each slide's chapter position (1 for the first chapter) in an outline text; slides before the first chapter are not in it. */
export function slideChapters(outline: string | null): Map<string, number> {
  const chapters = new Map<string, number>()
  if (!outline) return chapters
  let position = 0
  for (const entry of parseOutline(outline)) {
    if (entry.type === "section") position += 1
    else if (entry.type === "slide" && position > 0 && !chapters.has(entry.slug)) chapters.set(entry.slug, position)
  }
  return chapters
}
