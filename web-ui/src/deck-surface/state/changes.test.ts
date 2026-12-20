// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0

import { describe, expect, it } from "vitest"
import type { DeckSnapshot } from "@/deck-surface/ports"
import { deckChanged } from "./changes"

function snapshot(): DeckSnapshot {
  return {
    deckId: "decks/q3",
    title: "Q3 review",
    location: "decks/q3",
    owner: null,
    format: "pptx",
    slideSize: { width: 1920, height: 1080 },
    slideShape: null,
    brief: "# Brief\n",
    outline: "# Q3\n- [title] Q3\n",
    artDirection: "4c2a",
    template: "sample",
    slides: [
      { slug: "title", built: true, stamp: "a1" },
      { slug: "plan", built: false, stamp: null },
    ],
    check: { ok: true, errors: [], warnings: ["plan: no visual"], slugs: ["title", "plan"] },
    previewEnvironment: null,
    scriptWarnings: [],
    htmlDeck: null,
  }
}

/** One change per field, each alone. */
const CHANGES: Record<keyof DeckSnapshot, (s: DeckSnapshot) => DeckSnapshot> = {
  deckId: (s) => ({ ...s, deckId: "decks/q4" }),
  title: (s) => ({ ...s, title: null }),
  location: (s) => ({ ...s, location: null }),
  owner: (s) => ({ ...s, owner: "ana" }),
  format: (s) => ({ ...s, format: "html" }),
  slideSize: (s) => ({ ...s, slideSize: { width: 1280, height: 720 } }),
  slideShape: (s) => ({ ...s, slideShape: { width: 1920, height: 1440 } }),
  brief: (s) => ({ ...s, brief: "# Brief\nMore.\n" }),
  outline: (s) => ({ ...s, outline: null }),
  artDirection: (s) => ({ ...s, artDirection: "9f00" }),
  template: (s) => ({ ...s, template: null }),
  slides: (s) => ({ ...s, slides: s.slides.slice(0, 1) }),
  check: (s) => ({ ...s, check: null }),
  previewEnvironment: (s) => ({ ...s, previewEnvironment: { status: "unavailable", missing: ["LibreOffice"], install: "brew install libreoffice" } }),
  scriptWarnings: (s) => ({ ...s, scriptWarnings: [{ slug: "title", kinds: ["popup"] }] }),
  htmlDeck: (s) => ({ ...s, htmlDeck: { playerSrc: "player.html", build: "b1" } }),
}

describe("deckChanged", () => {
  it("the same snapshot has not changed", () => {
    const s = snapshot()
    expect(deckChanged(s, s)).toBe(false)
  })

  it("another reading with the same values has not changed, whatever the order of its keys", () => {
    const s = snapshot()
    const reordered = Object.fromEntries(Object.entries(snapshot()).reverse()) as unknown as DeckSnapshot
    reordered.check = { slugs: ["title", "plan"], warnings: ["plan: no visual"], errors: [], ok: true }
    reordered.slideSize = { height: 1080, width: 1920 }
    expect(deckChanged(s, reordered)).toBe(false)
    expect(deckChanged(reordered, s)).toBe(false)
  })

  it("covers every field of the snapshot", () => {
    expect(Object.keys(CHANGES).sort()).toEqual(Object.keys(snapshot()).sort())
  })

  it.each(Object.entries(CHANGES))("a change of %s alone is a change", (_field, change) => {
    const s = snapshot()
    expect(deckChanged(s, change(snapshot()))).toBe(true)
    expect(deckChanged(change(snapshot()), s)).toBe(true)
  })

  it.each([
    ["a slide's stamp", (s: DeckSnapshot) => { s.slides[1].stamp = "b1" }],
    ["a slide's built", (s: DeckSnapshot) => { s.slides[1].built = true }],
    ["the slides' order", (s: DeckSnapshot) => { s.slides.reverse() }],
    ["an error of the check", (s: DeckSnapshot) => { s.check!.errors.push("title: no message") }],
    ["slideShape from null to a value", (s: DeckSnapshot) => { s.slideShape = { width: 1920, height: 1080 } }],
    ["a word of a warning of the check", (s: DeckSnapshot) => { s.check!.warnings[0] = "plan: no visual yet" }],
  ])("a change inside a field is a change: %s", (_what, change) => {
    const next = snapshot()
    change(next)
    expect(deckChanged(snapshot(), next)).toBe(true)
  })

  it("a key left undefined is the key left out", () => {
    const withNote: DeckSnapshot = { ...snapshot(), previewEnvironment: { status: "unavailable", missing: [], install: "x", note: undefined } }
    const without: DeckSnapshot = { ...snapshot(), previewEnvironment: { status: "unavailable", missing: [], install: "x" } }
    expect(deckChanged(withNote, without)).toBe(false)
  })
})
