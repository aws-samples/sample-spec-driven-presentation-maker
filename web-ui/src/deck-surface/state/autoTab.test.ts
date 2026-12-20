// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0

import { describe, expect, it } from "vitest"
import type { DeckSnapshot } from "@/deck-surface/ports"
import { deckSnapshot as withStamps } from "@/test/deckSnapshot"
import { autoTabRule, type AutoTabInput } from "./autoTab"

/** A deck with what `change` gives, and the slides of `stamps`. */
const deckSnapshot = (change: Partial<DeckSnapshot> = {}, stamps: Record<string, string | null> = {}) => withStamps(stamps, change)

const empty = deckSnapshot()
const rule = (input: Partial<AutoTabInput>) => autoTabRule({ prev: empty, next: empty, prevPhase: null, phase: null, tabDecided: true, ...input })

describe("autoTabRule", () => {
  it("a spec that appeared brings its tab, the first in workflow order when several did", () => {
    expect(rule({ next: deckSnapshot({ outline: "- [a] A" }) })).toBe("outline")
    expect(rule({ next: deckSnapshot({ outline: "- [a] A", artDirection: "s1", brief: "# B" }) })).toBe("brief")
    expect(rule({ prev: deckSnapshot({ brief: "# B" }), next: deckSnapshot({ brief: "# B", artDirection: "s1" }) })).toBe("artDirection")
  })

  it("a spec that changed (not appeared) brings nothing", () => {
    expect(rule({ prev: deckSnapshot({ brief: "# A" }), next: deckSnapshot({ brief: "# B" }) })).toBeNull()
  })

  it("the phase brings its tab when it changes to a value", () => {
    expect(rule({ prevPhase: "outline", phase: "slides" })).toBe("slides")
    expect(rule({ prevPhase: null, phase: "brief" })).toBe("brief")
    expect(rule({ prevPhase: "slides", phase: "slides" })).toBeNull()
    expect(rule({ prevPhase: "slides", phase: null })).toBeNull()
  })

  it("the first slide with a stamp brings the Slides tab", () => {
    expect(rule({ prev: deckSnapshot({}, { a: null }), next: deckSnapshot({}, { a: "1" }) })).toBe("slides")
    expect(rule({ prev: deckSnapshot({}, { a: "1" }), next: deckSnapshot({}, { a: "1", b: "1" }) })).toBeNull()
  })

  it("the first slide beats the phase, the phase beats a spec", () => {
    const next = deckSnapshot({ brief: "# B" }, { a: "1" })
    expect(rule({ next, prevPhase: "brief", phase: "outline" })).toBe("slides")
    expect(rule({ next: deckSnapshot({ brief: "# B" }), prevPhase: "brief", phase: "outline" })).toBe("outline")
  })

  it("after `empty`, the first reading is compared with nothing", () => {
    expect(rule({ prev: "nothing", next: deckSnapshot({ brief: "# B" }, { a: "1" }) })).toBe("slides")
    expect(rule({ prev: "nothing", next: deckSnapshot({ brief: "# B" }) })).toBe("brief")
  })

  it("nothing to compare with, the same snapshot, or no tab decided: no snapshot rule", () => {
    const next = deckSnapshot({ brief: "# B" }, { a: "1" })
    expect(rule({ prev: null, next })).toBeNull()
    expect(rule({ prev: next, next })).toBeNull()
    expect(rule({ prev: empty, next: null })).toBeNull()
    expect(rule({ next, tabDecided: false, prevPhase: null, phase: "slides" })).toBeNull()
  })
})
