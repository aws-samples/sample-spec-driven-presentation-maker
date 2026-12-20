// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * The three rules by which the surface changes its tab on its own (design §3 item 1):
 *
 * | rule | when | to |
 * |---|---|---|
 * | a spec appeared | between two snapshots read one after the other, brief / art direction / outline went from null to a value (the first of them in that order when several did) | that tab |
 * | the phase changed | `agent.phase` is a value (not null) other than the one remembered | that tab |
 * | the first slide | between two snapshots, the number of slides with a stamp went from 0 to 1 or more | slides |
 *
 * When more than one happens in the same reading, the lower row wins (first slide, then phase,
 * then spec). The rules work only while the tab is decided; the first `ready` has nothing to
 * compare with and is decided by the first-tab rule instead (store.ts), except after `empty`,
 * where it is compared with nothing (`"nothing"`: no spec, no slide).
 *
 * Whether the switch happens or is held back (the reader is editing) is store.ts's business.
 */

import type { DeckSnapshot, SurfaceTab } from "@/deck-surface/ports"

export interface AutoTabInput {
  /** The snapshot read before; `"nothing"` for the one before the first `ready` that followed `empty`; null when there is none to compare with. */
  prev: DeckSnapshot | "nothing" | null
  /** The snapshot read now; null while there is none. */
  next: DeckSnapshot | null
  /** The phase the surface remembers (at mount, at a reset, then each render). */
  prevPhase: SurfaceTab | null
  phase: SurfaceTab | null
  /** Whether a tab was decided before this reading: the rules do nothing otherwise. */
  tabDecided: boolean
}

const SPECS = ["brief", "artDirection", "outline"] as const

const stamped = (deck: DeckSnapshot | "nothing") => (deck === "nothing" ? 0 : deck.slides.filter((slide) => slide.stamp !== null).length)
const spec = (deck: DeckSnapshot | "nothing", key: (typeof SPECS)[number]) => (deck === "nothing" ? null : deck[key])

/** The tab the strongest rule that happened goes to; null when none did. */
export function autoTabRule({ prev, next, prevPhase, phase, tabDecided }: AutoTabInput): SurfaceTab | null {
  if (!tabDecided) return null
  const compared = prev !== null && next !== null && prev !== next
  if (compared && stamped(prev) === 0 && stamped(next) > 0) return "slides"
  if (phase !== null && phase !== prevPhase) return phase
  if (compared) return SPECS.find((key) => spec(prev, key) == null && next[key] != null) ?? null
  return null
}
