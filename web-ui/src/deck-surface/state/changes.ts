// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * Whether a reading of the deck differs from the one shown. The outer part that reads the
 * deck again and again (the MCP Apps deck viewer's following) asks this after each reading:
 * the rule is the surface's, how often to read is the outer part's.
 */

import type { DeckSnapshot } from "@/deck-surface/ports"

/**
 * True when any field of the two snapshots differs. Fields are compared by value: arrays item
 * by item, objects key by key in any order. A key whose value is `undefined` counts as absent.
 */
export function deckChanged(a: DeckSnapshot, b: DeckSnapshot): boolean {
  return !same(a, b)
}

function same(a: unknown, b: unknown): boolean {
  if (Object.is(a, b)) return true
  if (typeof a !== "object" || typeof b !== "object" || a === null || b === null) return false
  if (Array.isArray(a) || Array.isArray(b)) {
    if (!Array.isArray(a) || !Array.isArray(b) || a.length !== b.length) return false
    return a.every((item, i) => same(item, b[i]))
  }
  const left = a as Record<string, unknown>
  const right = b as Record<string, unknown>
  const keys = (o: Record<string, unknown>) => Object.keys(o).filter((key) => o[key] !== undefined)
  const leftKeys = keys(left)
  if (leftKeys.length !== keys(right).length) return false
  return leftKeys.every((key) => right[key] !== undefined && same(left[key], right[key]))
}
