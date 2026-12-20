// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0

import { describe, expect, it } from "vitest"
import type { AgentState, DeckRead, DeckSnapshot, SurfaceTab } from "@/deck-surface/ports"
import { deckSnapshot as withStamps } from "@/test/deckSnapshot"
import { initialCore, pickTab, selectSlide, syncFromProps, type SurfaceCore, type SyncInput } from "./store"

/** A deck with what `change` gives, and the slides of `stamps`. */
const deckSnapshot = (change: Partial<DeckSnapshot> = {}, stamps: Record<string, string | null> = {}) => withStamps(stamps, change)

const ready = (deck: DeckSnapshot): DeckRead => ({ status: "ready", deck })
const LOADING: DeckRead = { status: "loading" }
const EMPTY: DeckRead = { status: "empty" }
const agent = (phase: SurfaceTab | null, busy = false): AgentState => ({ busy, phase })

type Step = Partial<Omit<SyncInput, "lastRevealSeq">> & { read: DeckRead }

/** The surface's renders one after the other, as DeckSurface applies them; each render settles. */
function surface(start: { phase?: SurfaceTab | null; initialTab?: SurfaceTab } = {}) {
  let core: SurfaceCore = initialCore(start.phase ?? null, start.initialTab)
  let last: number | null = null
  const handled: number[] = []
  return {
    render(step: Step) {
      const input: SyncInput = { editing: false, initialTab: start.initialTab, ...step, lastRevealSeq: last }
      const result = syncFromProps(core, input)
      core = result.core
      if (result.revealedSeq !== null) { last = result.revealedSeq; handled.push(result.revealedSeq) }
      // The render applied again with what it produced changes nothing (the derived state settles).
      const again = syncFromProps(core, { ...input, lastRevealSeq: last })
      expect(again.core).toBe(core)
      expect(again.revealedSeq).toBeNull()
      return core
    },
    pick(tab: SurfaceTab) { core = pickTab(core, tab); return core },
    get core() { return core },
    handled,
  }
}

const withSlides = deckSnapshot({ brief: "# B" }, { a: "1", b: "1" })
const withoutSlides = deckSnapshot({ brief: "# B" }, { a: null })

describe("the first tab", () => {
  it("is Slides for a deck with a stamped slide, Brief without, and nothing before the first ready", () => {
    const s = surface()
    expect(s.render({ read: LOADING }).tab).toBeNull()
    expect(s.render({ read: ready(withSlides) }).tab).toBe("slides")
    const t = surface()
    expect(t.render({ read: ready(withoutSlides) }).tab).toBe("brief")
  })

  it("is initialTab from the first render, loading or not", () => {
    const s = surface({ initialTab: "outline" })
    expect(s.render({ read: LOADING }).tab).toBe("outline")
    expect(s.render({ read: ready(withSlides) }).tab).toBe("outline")
  })

  it("is Brief from `empty`, and the first ready after it is compared with nothing", () => {
    const s = surface()
    expect(s.render({ read: EMPTY }).tab).toBe("brief")
    expect(s.render({ read: ready(deckSnapshot({ outline: "- [a] A" })) }).tab).toBe("outline")
    const t = surface()
    t.render({ read: EMPTY })
    // Cloud's new deck: the first reading has the brief and the slides; the slides win.
    expect(t.render({ read: ready(withSlides) }).tab).toBe("slides")
  })
})

describe("the first slide", () => {
  it("is the first with a stamp, kept through readings, and the one at its place when it goes", () => {
    const s = surface()
    expect(s.render({ read: ready(deckSnapshot({}, { a: null, b: "1", c: "1" })) }).selected).toBe("b")
    expect(s.render({ read: ready(deckSnapshot({}, { a: "1", b: "2", c: "1" })) }).selected).toBe("b")
    expect(s.render({ read: ready(deckSnapshot({}, { a: "1", c: "1" })) }).selected).toBe("c")
  })

  it("comes with the first slide of a deck that had none", () => {
    const s = surface()
    expect(s.render({ read: ready(deckSnapshot()) }).selected).toBeNull()
    expect(s.render({ read: ready(deckSnapshot({}, { a: "1" })) }).selected).toBe("a")
  })
})

describe("the automatic switch", () => {
  it("follows each rule while the reader is not editing", () => {
    const s = surface()
    s.render({ read: ready(deckSnapshot()) })
    expect(s.render({ read: ready(deckSnapshot({ brief: "# B" })) }).tab).toBe("brief")
    expect(s.render({ read: ready(deckSnapshot({ brief: "# B" })), agent: agent("outline") }).tab).toBe("outline")
    expect(s.render({ read: ready(deckSnapshot({ brief: "# B" }, { a: "1" })), agent: agent("outline") }).tab).toBe("slides")
  })

  it("two rules in one reading: the stronger wins", () => {
    const s = surface({ phase: "brief" })
    s.render({ read: ready(deckSnapshot()), agent: agent("brief") })
    expect(s.render({ read: ready(deckSnapshot({ outline: "- [a] A" }, { a: "1" })), agent: agent("outline") }).tab).toBe("slides")
  })

  it("the phase is compared with its value at mount: that value itself switches nothing", () => {
    const s = surface({ phase: "slides" })
    expect(s.render({ read: ready(withoutSlides), agent: agent("slides") }).tab).toBe("brief")
  })

  it("a change before the tab is decided only updates the phase remembered", () => {
    const s = surface({ phase: null })
    s.render({ read: LOADING, agent: agent("outline") })
    expect(s.core.prevPhase).toBe("outline")
    expect(s.render({ read: ready(withoutSlides), agent: agent("outline") }).tab).toBe("brief")
  })

  it("a deck switch keeps the page's phase and does not switch on it", () => {
    const s = surface()
    s.render({ read: ready(withoutSlides), agent: agent(null) })
    expect(s.render({ read: ready(withoutSlides), agent: agent("slides") }).tab).toBe("slides")
    s.render({ read: LOADING, agent: agent("slides") })
    expect(s.render({ read: ready(deckSnapshot({ deckId: "d2", brief: "# B" })), agent: agent("slides") }).tab).toBe("brief")
  })

  it("is held back while editing: the tab gets a dot, opening it clears the dot", () => {
    const s = surface()
    s.render({ read: ready(deckSnapshot({ brief: "# B" })) })
    s.pick("outline")
    let core = s.render({ read: ready(deckSnapshot({ brief: "# B" })), agent: agent("slides"), editing: true })
    expect(core).toMatchObject({ tab: "outline", held: ["slides"] })
    // Not done later: the editing ends, the tab stays.
    core = s.render({ read: ready(deckSnapshot({ brief: "# B" })), agent: agent("slides"), editing: false })
    expect(core).toMatchObject({ tab: "outline", held: ["slides"] })
    expect(s.pick("slides")).toMatchObject({ tab: "slides", held: [] })
  })

  it("an automatic switch to a tab with a dot clears it", () => {
    const s = surface()
    s.render({ read: ready(deckSnapshot()) })
    s.render({ read: ready(deckSnapshot()), agent: agent("outline"), editing: true })
    expect(s.core.held).toEqual(["outline"])
    expect(s.render({ read: ready(deckSnapshot()), agent: agent("brief") })).toMatchObject({ tab: "brief", held: ["outline"] })
    expect(s.render({ read: ready(deckSnapshot()), agent: agent("outline") })).toMatchObject({ tab: "outline", held: [] })
  })
})

describe("the reset", () => {
  it("on ready → loading: no tab, no slide, no dot", () => {
    const s = surface()
    s.render({ read: ready(withSlides) })
    s.render({ read: ready(withSlides), agent: agent("outline"), editing: true })
    expect(s.core.held).toEqual(["outline"])
    const core = s.render({ read: LOADING, agent: agent("outline") })
    expect(core).toMatchObject({ tab: null, selected: null, held: [], seen: null, resets: 1, prevPhase: "outline" })
  })

  it("on another deck while ready: the first tab and slide again", () => {
    const s = surface()
    s.render({ read: ready(withoutSlides) })
    const core = s.render({ read: ready(deckSnapshot({ deckId: "d2" }, { x: "1" })) })
    expect(core).toMatchObject({ tab: "slides", selected: "x", resets: 1 })
  })

  it("re-reads initialTab", () => {
    const s = surface({ initialTab: "outline" })
    s.render({ read: ready(withSlides) })
    s.pick("brief")
    expect(s.render({ read: LOADING }).tab).toBe("outline")
  })

  it("not on empty → ready, nor on loading → ready", () => {
    const s = surface()
    s.render({ read: EMPTY })
    s.pick("outline")
    expect(s.render({ read: ready(deckSnapshot()) })).toMatchObject({ tab: "outline", resets: 0 })
  })
})

describe("a slide asked for from outside", () => {
  it("on the first ready beats initialTab", () => {
    const s = surface({ initialTab: "outline" })
    s.render({ read: LOADING, reveal: { slug: "b", seq: 1 } })
    expect(s.handled).toEqual([])
    const core = s.render({ read: ready(withSlides), reveal: { slug: "b", seq: 1 } })
    expect(core).toMatchObject({ tab: "slides", selected: "b", revealed: 1 })
    expect(s.handled).toEqual([1])
  })

  it("an unknown slug only reports the seq", () => {
    const s = surface()
    s.render({ read: ready(withoutSlides) })
    const core = s.render({ read: ready(withoutSlides), reveal: { slug: "nope", seq: 4 } })
    expect(core).toMatchObject({ tab: "brief", revealed: 0 })
    expect(s.handled).toEqual([4])
  })

  it("is not handled while not ready, and each seq once, through a reset too", () => {
    const s = surface()
    s.render({ read: ready(withSlides), reveal: { slug: "b", seq: 2 } })
    s.render({ read: LOADING, reveal: { slug: "b", seq: 2 } })
    const core = s.render({ read: ready(withSlides), reveal: { slug: "b", seq: 2 } })
    expect(core.selected).toBe("a")
    expect(s.handled).toEqual([2])
  })

  it("takes effect while editing; a switch it overrides gets a dot", () => {
    const s = surface()
    s.render({ read: ready(deckSnapshot({}, { a: "1", b: "1" })) })
    s.pick("brief")
    const core = s.render({ read: ready(deckSnapshot({ outline: "- [a] A" }, { a: "1", b: "1" })), reveal: { slug: "b", seq: 1 } })
    expect(core).toMatchObject({ tab: "slides", selected: "b", held: ["outline"] })
  })
})

describe("the reader", () => {
  it("picks a tab and a slide", () => {
    const core = initialCore(null)
    expect(pickTab(core, "outline").tab).toBe("outline")
    expect(selectSlide(core, "a").selected).toBe("a")
    expect(selectSlide(core, null)).toBe(core)
  })
})
