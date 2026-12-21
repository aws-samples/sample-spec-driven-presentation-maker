// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * Reference keys of an import, made from the display names (fixed rules, nothing inferred).
 *
 * A name that is printable ASCII after NFKC and holds at least one letter becomes its key
 * (lowercase, runs outside `[a-z0-9_-]` turned into one `-`, 64 characters). Any other name
 * gets `asset-<n>`: `n` is the file's arrival number in this import, counted on from the
 * largest `asset-<n>` already in the destination, so renaming one file never moves another
 * file's number. A key already taken in the destination or earlier in the import gets `-2`,
 * `-3`, ... The keys are a preview until the import is saved; then they stay.
 */
import { MAX_NAME_LENGTH, uniqueName } from "@/lib/assets/defaults"

/** The key a display name makes, or "" when it makes none (non-ASCII, no letter). */
export function keyFromName(name: string): string {
  const text = name.normalize("NFKC")
  if (!/^[\x20-\x7e]+$/.test(text)) return ""
  const key = text
    .toLowerCase()
    .replace(/[^a-z0-9_-]+/g, "-")
    .replace(/-{2,}/g, "-")
    .replace(/^[-_]+|[-_]+$/g, "")
    .slice(0, MAX_NAME_LENGTH)
    .replace(/[-_]+$/, "")
  return /[a-z]/.test(key) ? key : ""
}

export interface KeyRow {
  id: string
  displayName: string
  /** The key an sdpm manifest.json gave the file; used when it follows the key rule. */
  fixedKey?: string
  /** 1-based arrival number of the file in this import. */
  seq: number
}

const NUMBERED = /^asset-(\d+)$/

/** `id -> key` for `rows` (in arrival order) against the destination's `existingKeys`. */
export function assignKeys(
  rows: readonly KeyRow[],
  existingKeys: readonly string[],
  assetNamePattern: string,
): Map<string, string> {
  const pattern = new RegExp(assetNamePattern)
  const taken = new Set(existingKeys)
  let base = 0
  for (const key of existingKeys) {
    const match = NUMBERED.exec(key)
    if (match) base = Math.max(base, Number(match[1]))
  }
  const out = new Map<string, string>()
  for (const row of rows) {
    const wanted = row.fixedKey && pattern.test(row.fixedKey)
      ? row.fixedKey
      : keyFromName(row.displayName) || `asset-${base + row.seq}`
    const key = uniqueName(wanted, taken)
    taken.add(key)
    out.set(row.id, key)
  }
  return out
}
