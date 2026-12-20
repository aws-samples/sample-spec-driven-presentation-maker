// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * What `check_specs` found (`SpecCheck`), read the way the deck viewer has read it: a finding
 * is "<file> line N: slide <slug> <what>", each part optional. Findings that say the same
 * thing are one group, said once, with the slides they name; eight warnings of one sentence,
 * one line each, pushed the outline off the panel.
 */

import type { SpecCheck } from "@/deck-surface/ports"

export interface Finding { line: number | null; slug: string | null; kind: string; text: string }
export interface FindingGroup { kind: string; level: "error" | "warning"; items: Finding[] }
/** A finding with the level of the group it is in. */
export type LevelledFinding = Finding & { level: FindingGroup["level"] }

export function splitFinding(text: string): Finding {
  let rest = String(text)
  let line: number | null = null
  const where = /^[\w.\-/]+ line (\d+):\s*(.*)$/.exec(rest)
  if (where) {
    line = Number(where[1])
    rest = where[2]
  }
  let slug: string | null = null
  const about = /^slide ([a-z0-9-]+)\s+(.+)$/.exec(rest)
  if (about) {
    slug = about[1]
    rest = about[2]
  }
  return { line, slug, kind: rest, text: String(text) }
}

/** In the order first seen: the errors' groups, then the warnings'. */
export function groupFindings(check: SpecCheck): FindingGroup[] {
  const group = (list: string[], level: FindingGroup["level"]) => {
    const order: FindingGroup[] = []
    const seen = new Map<string, FindingGroup>()
    for (const text of list) {
      const one = splitFinding(text)
      let found = seen.get(one.kind)
      if (!found) {
        found = { kind: one.kind, level, items: [] }
        seen.set(one.kind, found)
        order.push(found)
      }
      found.items.push(one)
    }
    return order
  }
  return [...group(check.errors, "error"), ...group(check.warnings, "warning")]
}

/** By slug, the findings that name that slide with their level, errors first. */
export function findingsBySlug(groups: FindingGroup[]): Map<string, LevelledFinding[]> {
  const by = new Map<string, LevelledFinding[]>()
  for (const g of groups) {
    for (const one of g.items) if (one.slug) by.set(one.slug, [...(by.get(one.slug) ?? []), { ...one, level: g.level }])
  }
  return by
}
