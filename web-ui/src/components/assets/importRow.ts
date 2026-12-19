// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * One file of the import dialog and the rules the dialog shows it by: the tags it gets from
 * folder names, the groups of the grid and whether cancelling loses anything.
 */
import type { RowState } from "@/lib/assets/importQueue"
import { defaultTags } from "@/lib/assets/defaults"
import { normTag } from "@/lib/assets/tagMatch"
import type { AssetView, RulesPayload } from "@/services/assetService"

export interface ImportRow {
  id: string
  file: Blob
  fileName: string
  /** Lowercased extension. */
  ext: string
  /** The `<img>` source (an object URL), or null without one. */
  previewUrl: string | null
  stem: string
  /** 1-based arrival number in this import (the `asset-<n>` of a name without a key). */
  seq: number
  displayName: string
  /** Further aliases from the file's v2 manifest entry, saved after `displayName` (not shown). */
  extraAliases: string[]
  /** The key of the file's sdpm manifest entry. */
  fixedKey?: string
  top: string | null
  folders: string[]
  /** Tags given by hand or by a manifest. */
  ownTags: string[]
  /** Folder-name tags taken off this file. */
  droppedAuto: string[]
  description: string
  kind: string
  background: string
  /** SHA-256 of the bytes ("" when unknown). */
  hash: string
  /** The user changed something on this file (cancelling asks first). */
  edited?: boolean
  state: RowState
  code?: string
  asset?: AssetView
  uploadId?: string
  staged?: boolean
}

/** Does `folder` name a kind (its value or label)? Such sub folders are not tags. */
const isKindWord = (folder: string, kindWords: ReadonlySet<string>) => kindWords.has(normTag(folder))

/** The tags a file gets from folder names: the top folder (unless taken off all files) and each sub folder. */
export function autoTags(row: ImportRow, folderOff: ReadonlySet<string>, kindWords: ReadonlySet<string>): string[] {
  const out: string[] = []
  if (row.top !== null && !folderOff.has(row.top)) out.push(row.top)
  for (const folder of row.folders) if (!isKindWord(folder, kindWords)) out.push(folder)
  return out.filter((tag) => !row.droppedAuto.includes(tag))
}

/** What is saved: folder-name tags then own tags, deduplicated, within the tag rules. */
export function effectiveTags(
  row: ImportRow,
  folderOff: ReadonlySet<string>,
  kindWords: ReadonlySet<string>,
  rules: RulesPayload,
): string[] {
  return defaultTags([...autoTags(row, folderOff, kindWords), ...row.ownTags], rules)
}

/** Cancelling would lose something the user entered. */
export function isDirty(rows: readonly ImportRow[], folderOff: ReadonlySet<string>): boolean {
  return folderOff.size > 0 || rows.some((r) => r.edited)
}

export interface RowGroup {
  key: string
  /** The sub folders joined, the top folder, or null for loose files. */
  label: string | null
  rows: ImportRow[]
}

/** Groups by folder, only when some file came from a sub folder; null otherwise. */
export function groupsOf(rows: readonly ImportRow[]): RowGroup[] | null {
  if (!rows.some((r) => r.folders.length > 0)) return null
  const groups = new Map<string, RowGroup>()
  for (const row of rows) {
    const key = `${row.top ?? ""}/${row.folders.join("/")}`
    let group = groups.get(key)
    if (!group) {
      group = { key, label: row.folders.length ? row.folders.join(" / ") : row.top, rows: [] }
      groups.set(key, group)
    }
    group.rows.push(row)
  }
  return [...groups.values()]
}

/** The order on screen: what Shift ranges, Enter and ‹ › walk through. */
export function screenOrder(rows: readonly ImportRow[]): ImportRow[] {
  const groups = groupsOf(rows)
  return groups ? groups.flatMap((g) => g.rows) : [...rows]
}

export type NewSourceIssue = "pattern" | "reserved" | "taken"

/** Why `name` cannot be a new source, or null ("" is not an issue to show). */
export function newSourceIssue(name: string, rules: RulesPayload, existing: readonly string[]): NewSourceIssue | null {
  if (!name) return null
  if (!new RegExp(rules.sourceNamePattern).test(name)) return "pattern"
  if (rules.reservedSources.includes(name)) return "reserved"
  if (existing.includes(name)) return "taken"
  return null
}
