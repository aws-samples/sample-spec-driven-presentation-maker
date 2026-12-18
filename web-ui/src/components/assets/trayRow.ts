// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * Import tray rows and their inline checks (design §8.3 "トレイの操作"). The checks mirror the
 * server's rules from `GET /assets/sources` so a row shows its problem in red before saving;
 * the server still makes the final decision.
 */
import type { RulesPayload } from "@/services/assetService"
import type { QueueRow } from "@/lib/assets/importQueue"

export interface TrayRow extends QueueRow {
  /** The original file name, shown next to the thumbnail. */
  fileName: string
  /** The manifest stem whose `assets:<source>/<stem>` reference stops resolving. */
  staleRef?: string
}

/** Translation keys (full paths) of a row's problems, by field. */
export interface RowIssues {
  name?: string
  source?: string
  tags?: string
  description?: string
}

/** The translation key of a source name's problem, or null when it can be used. */
export function sourceIssue(source: string, rules: RulesPayload): string | null {
  if (!source) return "assetTray.chooseDestination"
  if (!new RegExp(rules.sourceNamePattern).test(source)) return "assetRejects.source_invalid"
  if (rules.reservedSources.includes(source)) return "assetRejects.source_reserved"
  return null
}

/**
 * The problems of `row` among `rows`: name rule, a repeated name in the same source (other
 * rows of the tray, or `existing[source]` from `GET /assets/names`), tag and description limits.
 * Rows already saved have none.
 */
export function rowIssues(
  row: TrayRow,
  rows: readonly TrayRow[],
  existing: Readonly<Record<string, readonly string[]>>,
  rules: RulesPayload,
): RowIssues {
  const issues: RowIssues = {}
  if (row.state === "available") return issues
  if (!new RegExp(rules.assetNamePattern).test(row.name)) {
    issues.name = "assetRejects.name_invalid"
  } else if (rows.some((other) => other.id !== row.id && other.source === row.source && other.name === row.name)) {
    issues.name = "assetTray.duplicateName"
  } else if (existing[row.source]?.includes(row.name)) {
    issues.name = "assetRejects.name_taken"
  }
  const source = sourceIssue(row.source, rules)
  if (source) issues.source = source
  if (row.tags.length > rules.maxTags || row.tags.some((tag) => !tag.trim() || tag.length > rules.maxTagLength)) {
    issues.tags = "assetRejects.tags_invalid"
  }
  if (row.description.length > rules.maxDescriptionLength) issues.description = "assetRejects.description_too_long"
  return issues
}

export function hasIssues(issues: RowIssues): boolean {
  return Object.keys(issues).length > 0
}
