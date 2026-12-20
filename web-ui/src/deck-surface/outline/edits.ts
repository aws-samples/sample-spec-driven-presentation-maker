// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * Edits of the outline's document: pure functions that return a new document (or the same
 * one when nothing changes) and never mutate. New nodes are made by the caller and passed in,
 * so that the editor's reducer stays pure.
 *
 * A slide's chapter is the run of nodes after its `## ` line; `"root"` is the run before the
 * first chapter.
 */

import { preambleRange } from "./chapters"
import {
  blankLine,
  duplicateSlug,
  newNodeId,
  type OutlineDocument,
  type OutlineNode,
  type ProseNode,
  type SectionNode,
  type SlideNode,
} from "./outlineDocument"

/** Where a dragged slide lands: before a slide, or at the end of a chapter (`"root"`: before the first chapter). */
export type SlideDropTarget =
  | { kind: "slide"; id: string }
  | { kind: "chapter-end"; sectionId: string }

const isBlankLine = (node: OutlineNode | undefined): node is ProseNode => node?.type === "prose" && node.text === ""

export function replaceNode(doc: OutlineDocument, id: string, update: (node: OutlineNode) => OutlineNode): OutlineDocument {
  const index = doc.nodes.findIndex((node) => node.id === id)
  if (index < 0) return doc
  const nextNode = update(doc.nodes[index])
  if (nextNode === doc.nodes[index]) return doc
  const nodes = [...doc.nodes]
  nodes[index] = nextNode
  return { ...doc, nodes }
}

/** Where a node goes at the end of a chapter in `nodes`: after its last line that is not blank; -1 when there is no such chapter. */
function chapterEndIndex(nodes: OutlineNode[], sectionId: string): number {
  let start = 0
  if (sectionId !== "root") {
    const sectionIndex = nodes.findIndex((node) => node.id === sectionId && node.type === "section")
    if (sectionIndex < 0) return -1
    start = sectionIndex + 1
  }
  let end = start
  while (end < nodes.length && nodes[end].type !== "section") end++
  while (end > start && isBlankLine(nodes[end - 1])) end--
  return end
}

/** Add a slide at the end of a chapter, with a blank line after it. */
export function insertAtChapterEnd(doc: OutlineDocument, sectionId: string, node: SlideNode): OutlineDocument {
  const nodes = [...doc.nodes]
  const end = chapterEndIndex(nodes, sectionId)
  if (end < 0) return doc
  nodes.splice(end, 0, node, blankLine(doc.eol))
  return { ...doc, nodes }
}

/**
 * Move a slide to `target`, together with the blank lines that set it off: those after it (not
 * the document's last line), or those before it when it ends the document. Before a slide it goes
 * with them after it, at a chapter's end with them before it. So a move and the move back give
 * the same text, and the slides keep one blank line between them.
 */
export function moveSlideInDocument(doc: OutlineDocument, sourceId: string, target: SlideDropTarget): OutlineDocument {
  const sourceIndex = doc.nodes.findIndex((node) => node.id === sourceId && node.type === "slide")
  if (sourceIndex < 0) return doc
  if (target.kind === "slide" && target.id === sourceId) return doc
  const nodes = [...doc.nodes]
  let after = 0
  while (sourceIndex + 1 + after < nodes.length - 1 && isBlankLine(nodes[sourceIndex + 1 + after])) after++
  let before = 0
  if (after === 0 && sourceIndex === nodes.length - 1) while (sourceIndex - before > 0 && isBlankLine(nodes[sourceIndex - before - 1])) before++
  const run = nodes.splice(sourceIndex - before, 1 + before + after)
  const source = run[before]
  const blankLines = [...run.slice(0, before), ...run.slice(before + 1)]

  if (target.kind === "slide") {
    const targetIndex = nodes.findIndex((node) => node.id === target.id && node.type === "slide")
    if (targetIndex < 0) return doc
    nodes.splice(targetIndex, 0, source, ...blankLines)
    return { ...doc, nodes }
  }

  const end = chapterEndIndex(nodes, target.sectionId)
  if (end < 0) return doc
  nodes.splice(end, 0, ...blankLines, source)
  return { ...doc, nodes }
}

/** The chapter a node is in: the id of the `## ` line above it, or `"root"`. */
function chapterOf(nodes: OutlineNode[], index: number): string {
  for (let i = index - 1; i >= 0; i--) if (nodes[i].type === "section") return nodes[i].id
  return "root"
}

/**
 * Move a slide one place up or down. Inside a chapter it changes places with its neighbour;
 * at a chapter's edge it crosses into the next chapter (as its first slide) or the previous
 * one (as its last). Up from the first chapter goes before it only when slides are already
 * there. Returns the same document when the slide cannot move.
 */
export function nudgeSlide(doc: OutlineDocument, id: string, direction: -1 | 1): OutlineDocument {
  const nodes = doc.nodes
  const from = nodes.findIndex((node) => node.id === id && node.type === "slide")
  if (from < 0) return doc
  let i = from + direction
  while (i >= 0 && i < nodes.length && nodes[i].type === "prose") i += direction
  if (i < 0 || i >= nodes.length) return doc
  const hit = nodes[i]
  if (hit.type === "slide") {
    const next = [...nodes]
    next[from] = hit
    next[i] = nodes[from]
    return { ...doc, nodes: next }
  }
  if (direction === 1) {
    // Down past the next chapter's heading: before its first slide, or at its end when it has none.
    let first = i + 1
    while (first < nodes.length && nodes[first].type === "prose") first++
    const target: SlideDropTarget = nodes[first]?.type === "slide"
      ? { kind: "slide", id: nodes[first].id }
      : { kind: "chapter-end", sectionId: hit.id }
    return moveSlideInDocument(doc, id, target)
  }
  // Up past its own chapter's heading: to the end of the chapter before.
  const previous = chapterOf(nodes, i)
  if (previous === "root" && !nodes.slice(0, i).some((node) => node.type === "slide")) return doc
  return moveSlideInDocument(doc, id, { kind: "chapter-end", sectionId: previous })
}

/** A copy of `source` to put after it: a new id, a slug not used yet, every line written anew. */
export function slideCopy(doc: OutlineDocument, source: SlideNode): SlideNode {
  return {
    ...source,
    id: newNodeId(),
    slug: duplicateSlug(doc, source.slug),
    raw: undefined,
    subItems: source.subItems.map((item) => ({ ...item, raw: undefined })),
  }
}

export function insertAfter(doc: OutlineDocument, id: string, node: OutlineNode): OutlineDocument {
  const index = doc.nodes.findIndex((entry) => entry.id === id)
  if (index < 0) return doc
  const nodes = [...doc.nodes]
  nodes.splice(index + 1, 0, node)
  return { ...doc, nodes }
}

export function deleteSlide(doc: OutlineDocument, id: string): OutlineDocument {
  if (!doc.nodes.some((node) => node.id === id && node.type === "slide")) return doc
  return { ...doc, nodes: doc.nodes.filter((node) => node.id !== id) }
}

/** Delete a chapter's heading; its slides stay, in the chapter before. */
export function deleteSection(doc: OutlineDocument, id: string): OutlineDocument {
  if (!doc.nodes.some((node) => node.id === id && node.type === "section")) return doc
  return { ...doc, nodes: doc.nodes.filter((node) => node.id !== id) }
}

/** Add a chapter at the end, set off by blank lines. */
export function appendSection(doc: OutlineDocument, section: SectionNode): OutlineDocument {
  const nodes = [...doc.nodes]
  if (nodes.length > 0 && !isBlankLine(nodes.at(-1))) nodes.push(blankLine(doc.eol))
  nodes.push(section, blankLine(doc.eol))
  return { ...doc, nodes }
}

/** A new slug for a slide; its line is written anew. */
export function setSlideSlug(node: SlideNode, slug: string): SlideNode {
  const next = slug.trim()
  if (next === node.slug) return node
  return { ...node, slug: next, raw: undefined }
}

/**
 * Write the preamble: its lines replace the preamble's lines; the blank lines around it stay.
 * A first preamble goes under the title, set off by blank lines. The same text returns the same document.
 */
export function setPreamble(doc: OutlineDocument, text: string): OutlineDocument {
  const lines = text.replace(/\r/g, "").split("\n")
  while (lines.length > 0 && lines[0].trim() === "") lines.shift()
  while (lines.length > 0 && lines.at(-1)!.trim() === "") lines.pop()
  const { from, to } = preambleRange(doc)
  const current = doc.nodes.slice(from, to).map((node) => (node.type === "prose" ? node.text : ""))
  if (current.join("\n") === lines.join("\n")) return doc

  const cr = doc.eol === "\r\n"
  const fresh: ProseNode[] = lines.map((line) => ({ id: newNodeId(), type: "prose", text: line, cr }))
  const before = doc.nodes.slice(0, from)
  const after = doc.nodes.slice(to)
  if (from === to && fresh.length > 0) {
    // No preamble yet: a blank line between it and the title above, and the chapters below.
    if (before.length > 0 && !isBlankLine(before.at(-1))) fresh.unshift(blankLine(doc.eol))
    if (after.length > 0 && !isBlankLine(after[0])) fresh.push(blankLine(doc.eol))
  }
  if (fresh.length === 0 && isBlankLine(before.at(-1)) && isBlankLine(after[0])) after.shift()
  return { ...doc, nodes: [...before, ...fresh, ...after] }
}
