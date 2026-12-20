// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * The outline editor's state as a pure reducer: the document being edited, the text it was
 * last saved as (`base`), the last text read from the deck (`latestSeen`) and 100 steps of
 * history each way.
 *
 * - `sync(latest)`: a new reading of the deck. Without edits the document becomes it (node ids
 *   kept where they match, so rows keep their keys); with edits only `latestSeen` moves, and
 *   the message sent later says the file was overwritten.
 * - `edit(update, record)`: `record: false` for typing in a field, whose history step is
 *   `commit(before)` when the field is left (`restore(before)` takes it back).
 * - `reset(deckId, text)`: another deck; everything starts again.
 */

import { parseOutlineDocument, serializeOutline, type OutlineDocument, type SectionNode, type SlideNode } from "./outlineDocument"
import { diffLines, diffStats, type DiffOp, type DiffStats } from "./unifiedDiff"

export const HISTORY_STEPS = 100

export interface EditorState {
  deckId: string | null
  doc: OutlineDocument
  base: string
  latestSeen: string
  past: OutlineDocument[]
  future: OutlineDocument[]
}

export type EditorAction =
  | { type: "sync"; latest: string }
  | { type: "edit"; update: (doc: OutlineDocument) => OutlineDocument; record: boolean }
  | { type: "commit"; before: OutlineDocument }
  | { type: "restore"; before: OutlineDocument }
  | { type: "undo" }
  | { type: "redo" }
  | { type: "discard" }
  | { type: "markSaved"; text: string }
  | { type: "reset"; deckId: string | null; text: string }

export function initEditor(deckId: string | null, text: string): EditorState {
  return { deckId, doc: parseOutlineDocument(text), base: text, latestSeen: text, past: [], future: [] }
}

function sameDocument(a: OutlineDocument, b: OutlineDocument): boolean {
  return serializeOutline(a) === serializeOutline(b)
}

const remember = (past: OutlineDocument[], doc: OutlineDocument) => [...past.slice(-(HISTORY_STEPS - 1)), doc]

/** Keep node ids stable when a new reading replaces a clean document. */
export function reconcileIds(previous: OutlineDocument, next: OutlineDocument): OutlineDocument {
  const slideIds = new Map(
    previous.nodes.filter((node): node is SlideNode => node.type === "slide").map((node) => [node.slug, node.id]),
  )
  const sections = previous.nodes.filter((node): node is SectionNode => node.type === "section")
  let sectionIndex = 0
  const proseBuckets = new Map<string, string[]>()
  for (const node of previous.nodes) {
    if (node.type !== "prose") continue
    const bucket = proseBuckets.get(node.text) ?? []
    bucket.push(node.id)
    proseBuckets.set(node.text, bucket)
  }

  return {
    ...next,
    nodes: next.nodes.map((node) => {
      if (node.type === "slide") return { ...node, id: slideIds.get(node.slug) ?? node.id }
      if (node.type === "section") {
        const prior = sections[sectionIndex++]
        return { ...node, id: prior?.id ?? node.id }
      }
      const bucket = proseBuckets.get(node.text)
      return { ...node, id: bucket?.shift() ?? node.id }
    }),
  }
}

export function editorReducer(state: EditorState, action: EditorAction): EditorState {
  switch (action.type) {
    case "sync": {
      if (action.latest === state.latestSeen) return state
      if (isDirty(state)) return { ...state, latestSeen: action.latest }
      const doc = reconcileIds(state.doc, parseOutlineDocument(action.latest))
      return { ...state, doc, base: action.latest, latestSeen: action.latest, past: [], future: [] }
    }
    case "edit": {
      const next = action.update(state.doc)
      if (next === state.doc || sameDocument(next, state.doc)) return state
      return {
        ...state,
        doc: next,
        past: action.record ? remember(state.past, state.doc) : state.past,
        future: action.record ? [] : state.future,
      }
    }
    case "commit":
      if (sameDocument(action.before, state.doc)) return state
      return { ...state, past: remember(state.past, action.before), future: [] }
    case "restore":
      return action.before === state.doc ? state : { ...state, doc: action.before }
    case "undo": {
      const prior = state.past.at(-1)
      if (!prior) return state
      return { ...state, doc: prior, past: state.past.slice(0, -1), future: [state.doc, ...state.future].slice(0, HISTORY_STEPS) }
    }
    case "redo": {
      const next = state.future[0]
      if (!next) return state
      return { ...state, doc: next, past: remember(state.past, state.doc), future: state.future.slice(1) }
    }
    case "discard":
      return {
        ...state,
        doc: reconcileIds(state.doc, parseOutlineDocument(state.latestSeen)),
        base: state.latestSeen,
        past: [],
        future: [],
      }
    case "markSaved":
      return { ...state, base: action.text, latestSeen: action.text, past: [], future: [] }
    case "reset":
      return initEditor(action.deckId, action.text)
  }
}

export function currentText(state: EditorState): string {
  return serializeOutline(state.doc)
}

export function isDirty(state: EditorState): boolean {
  return currentText(state) !== state.base
}

/** The lines changed since the last save, and how many were added and deleted. */
export function editorDiff(state: EditorState): { operations: DiffOp[]; stats: DiffStats } {
  const operations = diffLines(state.base, currentText(state))
  return { operations, stats: diffStats(operations) }
}
