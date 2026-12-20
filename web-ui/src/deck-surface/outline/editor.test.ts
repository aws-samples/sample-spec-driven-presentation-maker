// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0

import { describe, expect, it } from "vitest"
import { getSubItemText, newSlide, nextPlaceholderSlug, setSlideMessage, setSubItemText, type OutlineDocument, type SlideNode } from "./outlineDocument"
import { deleteSlide, insertAfter, insertAtChapterEnd, replaceNode, slideCopy } from "./edits"
import { currentText, editorDiff, editorReducer, HISTORY_STEPS, initEditor, isDirty, type EditorAction, type EditorState } from "./editor"

const BASE = [
  "# Deck",
  "",
  "## Opening",
  "",
  "- [one] First claim",
  "  - body: First body",
  "",
  "- [two] Second claim",
  "  - visual: Chart",
  "",
].join("\n")

const slides = (doc: OutlineDocument) => doc.nodes.filter((node): node is SlideNode => node.type === "slide")
const run = (state: EditorState, ...actions: EditorAction[]) => actions.reduce(editorReducer, state)
const onSlide = (id: string, update: (node: SlideNode) => SlideNode): EditorAction => ({
  type: "edit",
  record: false,
  update: (doc) => replaceNode(doc, id, (node) => (node.type === "slide" ? update(node) : node)),
})
const record = (update: (doc: OutlineDocument) => OutlineDocument): EditorAction => ({ type: "edit", update, record: true })

describe("the outline editor", () => {
  it("tracks text edits as one history step committed from focus to blur", () => {
    let state = initEditor("d1", BASE)
    const first = slides(state.doc)[0]
    let before = state.doc

    state = run(state, onSlide(first.id, (node) => setSubItemText(node, "body", "Edited line one\nEdited line two")))
    expect(isDirty(state)).toBe(true)
    expect(editorDiff(state).stats).toEqual({ added: 2, deleted: 1 })
    expect(state.past).toHaveLength(0)

    state = run(state, { type: "commit", before })
    expect(state.past).toHaveLength(1)
    state = run(state, { type: "undo" })
    expect(getSubItemText(slides(state.doc)[0], "body")).toBe("First body")
    state = run(state, { type: "redo" })
    expect(getSubItemText(slides(state.doc)[0], "body")).toBe("Edited line one\nEdited line two")

    // Leaving a field without a change adds no step.
    before = state.doc
    const steps = state.past.length
    state = run(state, onSlide(first.id, (node) => setSubItemText(node, "body", "Edited line one\nEdited line two")), { type: "commit", before })
    expect(state.past).toHaveLength(steps)
  })

  it("accepts live content while clean and freezes the local document while dirty", () => {
    let state = initEditor("d1", BASE)
    const cleanUpdate = BASE.replace("First claim", "Agent clean update")
    state = run(state, { type: "sync", latest: cleanUpdate })
    expect(slides(state.doc)[0].message).toBe("Agent clean update")
    expect(state.base).toBe(cleanUpdate)

    const before = state.doc
    state = run(state, onSlide(slides(state.doc)[0].id, (node) => setSlideMessage(node, "My local edit")), { type: "commit", before })
    const laterUpdate = cleanUpdate.replace("Second claim", "Agent later update")
    state = run(state, { type: "sync", latest: laterUpdate })
    expect(slides(state.doc)[0].message).toBe("My local edit")
    expect(slides(state.doc)[1].message).toBe("Second claim")
    expect(state.latestSeen).toBe(laterUpdate)
    expect(state.base).toBe(cleanUpdate)

    state = run(state, { type: "discard" })
    expect(slides(state.doc)[1].message).toBe("Agent later update")
    expect(state.base).toBe(laterUpdate)
    expect(isDirty(state)).toBe(false)
    expect(state.past).toHaveLength(0)
  })

  it("keeps node ids when a new reading replaces a clean document", () => {
    let state = initEditor("d1", BASE)
    const ids = slides(state.doc).map((slide) => slide.id)
    state = run(state, { type: "sync", latest: BASE.replace("First claim", "Changed") })
    expect(slides(state.doc).map((slide) => slide.id)).toEqual(ids)
  })

  it("adds, duplicates, deletes, undoes, and redoes slides", () => {
    let state = initEditor("d1", BASE)
    const section = state.doc.nodes.find((node) => node.type === "section")!
    const added = newSlide(nextPlaceholderSlug(state.doc))
    state = run(state, record((doc) => insertAtChapterEnd(doc, section.id, added)))
    expect(slides(state.doc).map((slide) => slide.slug)).toEqual(["one", "two", "slide-3"])

    const copy = slideCopy(state.doc, slides(state.doc)[2])
    state = run(state, record((doc) => insertAfter(doc, added.id, copy)))
    expect(slides(state.doc).map((slide) => slide.slug)).toContain("slide-3-copy")

    state = run(state, record((doc) => deleteSlide(doc, copy.id)))
    expect(slides(state.doc).map((slide) => slide.slug)).not.toContain("slide-3-copy")
    state = run(state, { type: "undo" })
    expect(slides(state.doc).map((slide) => slide.slug)).toContain("slide-3-copy")
    state = run(state, { type: "redo" })
    expect(slides(state.doc).map((slide) => slide.slug)).not.toContain("slide-3-copy")
  })

  it("keeps 100 steps of history", () => {
    let state = initEditor("d1", "- [a] 0\n")
    const id = slides(state.doc)[0].id
    for (let i = 1; i <= HISTORY_STEPS + 20; i++) {
      state = run(state, record((doc) => replaceNode(doc, id, (node) => (node.type === "slide" ? setSlideMessage(node, String(i)) : node))))
    }
    expect(state.past).toHaveLength(HISTORY_STEPS)
    for (let i = 0; i < HISTORY_STEPS + 5; i++) state = run(state, { type: "undo" })
    expect(slides(state.doc)[0].message).toBe("20")
    expect(state.future).toHaveLength(HISTORY_STEPS)
  })

  it("restores a document taken before a cancelled change", () => {
    let state = initEditor("d1", BASE)
    const before = state.doc
    state = run(state, onSlide(slides(state.doc)[0].id, (node) => setSlideMessage(node, "Typed")), { type: "restore", before })
    expect(state.doc).toBe(before)
    expect(isDirty(state)).toBe(false)
  })

  it("marks a text as saved: it is the new base and the history is gone", () => {
    let state = initEditor("d1", BASE)
    state = run(state, record((doc) => replaceNode(doc, slides(doc)[0].id, (node) => (node.type === "slide" ? setSlideMessage(node, "Saved") : node))))
    const text = currentText(state)
    state = run(state, { type: "markSaved", text })
    expect(state.base).toBe(text)
    expect(state.latestSeen).toBe(text)
    expect(isDirty(state)).toBe(false)
    expect(state.past).toHaveLength(0)
  })

  it("starts again for another deck", () => {
    let state = initEditor("d1", BASE)
    state = run(state, record((doc) => deleteSlide(doc, slides(doc)[0].id)))
    state = run(state, { type: "reset", deckId: "d2", text: "- [x] Other\n" })
    expect(state.deckId).toBe("d2")
    expect(slides(state.doc).map((slide) => slide.slug)).toEqual(["x"])
    expect(state.past).toHaveLength(0)
    expect(isDirty(state)).toBe(false)
  })

  it("returns the same state when nothing changes", () => {
    const state = initEditor("d1", BASE)
    expect(run(state, { type: "sync", latest: BASE })).toBe(state)
    expect(run(state, { type: "undo" })).toBe(state)
    expect(run(state, { type: "redo" })).toBe(state)
    expect(run(state, record((doc) => doc))).toBe(state)
  })
})
