// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * followChange — the one rule by which the stage moves to a slide that changed.
 *
 * The stage moves to a changed slide while the reader is on the Slides tab, the comment tool is
 * off, nothing is being edited and the reader last chose a slide at least 3 s ago (`canFollow`).
 * Several slides changed in one reading: the last of them in the outline's order. While the stage
 * is drawing (the agent's drawing of a changed slide), nothing moves: the change waits, replaced by
 * the latest one, and when the drawing ends the conditions are looked at again; failing them, it is
 * dropped. With reduced motion there is no drawing to wait for. A slide the reader chooses drops
 * the waiting one (the caller does that).
 *
 * The drawing itself is shown only for a slide whose stamp differs from the one last drawn on the
 * stage (`drawn`, seeded with every stamp of the first reading, so a deck opens still), that has a
 * changed part, while the stage is seen.
 */

import type { SlideStamp } from "@/deck-surface/ports"

/** How long a reader's own choice of slide holds the stage still. */
export const FOLLOW_PAUSE_MS = 3000

export interface FollowState {
  /** The slide on the stage. */
  stage: string | null
  /** A changed slide waiting for the drawing to end. */
  waiting: string | null
  drawing: boolean
  reducedMotion: boolean
  canFollow: boolean
}

export interface FollowStep { stage: string | null; waiting: string | null }

/** The slides whose preview changed (or appeared) between two readings, in the outline's order. */
export function changedSlides(prev: readonly SlideStamp[], next: readonly SlideStamp[]): string[] {
  const before = new Map(prev.map((slide) => [slide.slug, slide.stamp]))
  return next.filter((slide) => slide.stamp !== null && before.get(slide.slug) !== slide.stamp).map((slide) => slide.slug)
}

/** Whether a change may move the stage now. */
export function followAllowed(o: { active: boolean; toolOn: boolean; editing: boolean; lastPick: number; now: number }): boolean {
  return o.active && !o.toolOn && !o.editing && o.now - o.lastPick >= FOLLOW_PAUSE_MS
}

/**
 * The stage and the waiting slide after a new reading. `prev` is null for the first reading,
 * which is not a change.
 */
export function nextStageSlide(prev: readonly SlideStamp[] | null, next: readonly SlideStamp[], state: FollowState): FollowStep {
  const present = (slug: string | null) => (slug !== null && next.some((slide) => slide.slug === slug) ? slug : null)
  const changed = prev ? changedSlides(prev, next) : []
  if (changed.length === 0) return { stage: state.stage, waiting: present(state.waiting) }
  const last = changed[changed.length - 1]
  // The slide on the stage changed itself: it is drawn again where it is.
  if (last === state.stage) return { stage: state.stage, waiting: null }
  if (state.drawing && !state.reducedMotion) return { stage: state.stage, waiting: last }
  return { stage: state.canFollow ? last : state.stage, waiting: null }
}

/** When the drawing ends: the waiting slide goes on the stage if the conditions still hold. */
export function afterDrawing(state: Pick<FollowState, "stage" | "waiting" | "canFollow">, slides: readonly SlideStamp[]): FollowStep {
  const waiting = state.waiting
  const go = waiting !== null && state.canFollow && slides.some((slide) => slide.slug === waiting)
  return { stage: go ? waiting : state.stage, waiting: null }
}

/** The stamp each slide had in the first reading: those slides are not drawn when shown. */
export function seedDrawn(slides: readonly SlideStamp[]): Map<string, string | null> {
  return new Map(slides.map((slide) => [slide.slug, slide.stamp]))
}

/** Whether the stage shows the drawing for this slide's content. */
export function shouldDraw(
  drawn: ReadonlyMap<string, string | null>, slug: string, stamp: string, parts: readonly { changed: boolean }[], seen: boolean,
): boolean {
  return seen && drawn.get(slug) !== stamp && parts.some((part) => part.changed)
}
