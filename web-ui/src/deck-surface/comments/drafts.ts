// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * Unsent comment frames, kept per deck through the surface's storage (`sdpm-review-drafts:<deckId>`,
 * `{v: 1, seq, frames}`, rects in slide px). What is read back is not trusted: a stored value
 * of the wrong shape is dropped. The storage never throws (`guardedStorage`), so drawing never fails.
 */

import type { SurfaceStorage } from "@/deck-surface/ports"
import type { Rect } from "./geometry"
import { NAME_RE } from "./limits"
import { nextSeq } from "./naming"

export interface DraftFrame {
  name: string
  slide: string
  rect: Rect
  text: string
}

export interface DraftState {
  /** Next sequence number for `frameName`; only grows, so deleted names are not reused. */
  seq: number
  frames: DraftFrame[]
}

const VERSION = 1
export const EMPTY_DRAFTS: DraftState = { seq: 0, frames: [] }

export function draftsKey(deckId: string): string {
  return `sdpm-review-drafts:${deckId}`
}

const isRecord = (v: unknown): v is Record<string, unknown> => typeof v === "object" && v !== null && !Array.isArray(v)

function parseFrame(v: unknown): DraftFrame | null {
  if (!isRecord(v)) return null
  const { name, slide, rect, text } = v
  if (typeof name !== "string" || !NAME_RE.test(name) || typeof slide !== "string" || typeof text !== "string") return null
  if (!Array.isArray(rect) || rect.length !== 4 || !rect.every(n => typeof n === "number" && Number.isFinite(n))) return null
  return { name, slide, rect: [rect[0], rect[1], rect[2], rect[3]], text }
}

/** Drafts stored for `deckId`; empty when nothing (or something malformed) is stored. */
export function loadDrafts(storage: SurfaceStorage, deckId: string): DraftState {
  const raw = storage.get(draftsKey(deckId))
  if (!raw) return { ...EMPTY_DRAFTS, frames: [] }
  let data: unknown
  try { data = JSON.parse(raw) } catch { return { ...EMPTY_DRAFTS, frames: [] } }
  if (!isRecord(data) || data.v !== VERSION || !Array.isArray(data.frames)) return { ...EMPTY_DRAFTS, frames: [] }
  const frames: DraftFrame[] = []
  for (const f of data.frames) {
    const frame = parseFrame(f)
    if (!frame) return { ...EMPTY_DRAFTS, frames: [] }
    if (!frames.some(x => x.name === frame.name)) frames.push(frame)
  }
  const stored = typeof data.seq === "number" && Number.isInteger(data.seq) && data.seq >= 0 ? data.seq : 0
  return { seq: Math.max(stored, nextSeq(frames.map(f => f.name))), frames }
}

/** Store drafts for `deckId`. */
export function saveDrafts(storage: SurfaceStorage, deckId: string, state: DraftState): void {
  storage.set(draftsKey(deckId), JSON.stringify({ v: VERSION, seq: state.seq, frames: state.frames }))
}
