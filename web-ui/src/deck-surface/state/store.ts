// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * The surface's own state that follows from its props: the tab, the dots on the tabs an
 * automatic switch was held back from, the phase remembered, the selected slide, the snapshot
 * the next reading is compared with, and how often a slide was asked for from outside.
 *
 * `syncFromProps` is pure; DeckSurface applies it during render (the derived-state pattern)
 * and keeps the result. It applies, in this order (design §2.2):
 *
 * 1. the reset: the reading left `ready`, or `ready` now shows another deck. Everything here
 *    goes back to the start; the phase remembered is the current one; the tab is `initialTab`.
 * 2. the first tab: `initialTab`; else the first `ready` (slides when a slide has a stamp,
 *    else brief); `empty` decides brief.
 * 3. the first slide (`initialSlide`), and the one kept through later readings (`keptSlide`).
 * 4. the automatic switch (autoTab.ts), held back while the reader is editing: the tab gets a
 *    dot, and opening it clears the dot.
 * 5. a slide asked for from outside (`reveal`): a new `seq` while `ready` brings the Slides tab
 *    and that slide when the deck has it; the `seq` is handled either way.
 *
 * The last `seq` handled is not part of the state reset (the same request never takes effect
 * twice): the caller keeps it and passes it in.
 */

import type { AgentState, DeckRead, DeckSnapshot, SurfaceTab } from "@/deck-surface/ports"
import { initialSlide, keptSlide } from "@/deck-surface/slides/selection"
import { autoTabRule } from "./autoTab"

export interface SurfaceCore {
  /** null until the first tab is decided. */
  tab: SurfaceTab | null
  /** The tabs an automatic switch was held back from, each once. */
  held: SurfaceTab[]
  prevPhase: SurfaceTab | null
  selected: string | null
  /** The last snapshot shown; `"nothing"` while the reading is `empty`; null before the first. */
  seen: DeckSnapshot | "nothing" | null
  /** Counts the slides brought from outside (the stage follows each). */
  revealed: number
  /** Counts the resets: the caller tells the page the state is back at its start. */
  resets: number
}

export interface SyncInput {
  read: DeckRead
  agent?: AgentState
  reveal?: { slug: string; seq: number }
  initialTab?: SurfaceTab
  /** The reader is editing: an automatic switch is held back. */
  editing: boolean
  /** The last `seq` of `reveal` handled; kept by the caller through resets. */
  lastRevealSeq: number | null
}

export interface SyncResult {
  core: SurfaceCore
  /** The `seq` handled in this render, else null. */
  revealedSeq: number | null
}

export function initialCore(phase: SurfaceTab | null, initialTab?: SurfaceTab, resets = 0): SurfaceCore {
  return { tab: initialTab ?? null, held: [], prevPhase: phase, selected: null, seen: null, revealed: 0, resets }
}

const NO_REVEAL: SyncResult["revealedSeq"] = null

export function syncFromProps(core: SurfaceCore, { read, agent, reveal, initialTab, editing, lastRevealSeq }: SyncInput): SyncResult {
  const phase = agent?.phase ?? null
  const deck = read.status === "ready" ? read.deck : null
  let next = core

  // 1. The reset.
  if (typeof core.seen === "object" && core.seen !== null && (!deck || deck.deckId !== core.seen.deckId)) {
    next = initialCore(phase, initialTab, core.resets + 1)
  }

  // 2. The first tab.
  const decidedBefore = next.tab !== null
  let tab = next.tab
  if (tab === null) {
    if (initialTab) tab = initialTab
    else if (deck && next.seen === null) tab = deck.slides.some((slide) => slide.stamp !== null) ? "slides" : "brief"
    else if (read.status === "empty") tab = "brief"
  }

  // 3. The selected slide.
  let selected = next.selected
  if (deck) {
    const before = typeof next.seen === "object" && next.seen !== null ? next.seen : null
    if (!before || before.slides !== deck.slides || selected === null) {
      selected = (before ? keptSlide(before.slides, deck.slides, selected) : null) ?? initialSlide(deck.slides)
    }
  }

  // 4. The automatic switch.
  let held = next.held
  let switchedTo: SurfaceTab | null = null
  const target = autoTabRule({ prev: deck ? next.seen : null, next: deck, prevPhase: next.prevPhase, phase, tabDecided: decidedBefore })
  if (target !== null && target !== tab) {
    if (editing) {
      if (!held.includes(target)) held = [...held, target]
    } else {
      tab = target
      switchedTo = target
      held = held.filter((t) => t !== target)
    }
  }

  // 5. A slide asked for from outside.
  let revealed = next.revealed
  let revealedSeq = NO_REVEAL
  if (reveal && deck && reveal.seq !== lastRevealSeq) {
    revealedSeq = reveal.seq
    if (deck.slides.some((slide) => slide.slug === reveal.slug)) {
      if (switchedTo !== null && switchedTo !== "slides" && !held.includes(switchedTo)) held = [...held, switchedTo]
      tab = "slides"
      selected = reveal.slug
      revealed += 1
      held = held.filter((t) => t !== "slides")
    }
  }

  const seen: SurfaceCore["seen"] = deck ?? (read.status === "empty" || next.seen === "nothing" ? "nothing" : next.seen)
  if (
    tab === next.tab && held === next.held && phase === next.prevPhase && selected === next.selected
    && seen === next.seen && revealed === next.revealed
  ) return { core: next, revealedSeq }
  return { core: { ...next, tab, held, prevPhase: phase, selected, seen, revealed }, revealedSeq }
}

/** The reader opened a tab: it is the tab now, and its dot goes. */
export function pickTab(core: SurfaceCore, tab: SurfaceTab): SurfaceCore {
  if (core.tab === tab && !core.held.includes(tab)) return core
  return { ...core, tab, held: core.held.filter((t) => t !== tab) }
}

export function selectSlide(core: SurfaceCore, slug: string | null): SurfaceCore {
  return core.selected === slug ? core : { ...core, selected: slug }
}
