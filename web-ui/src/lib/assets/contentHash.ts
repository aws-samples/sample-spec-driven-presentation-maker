// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/** Files of one import with the same bytes: only byte-identical files, never "similar" ones. */

/** SHA-256 of a blob as lowercase hex ("" when the browser has no Web Crypto). */
export async function sha256Hex(blob: Blob): Promise<string> {
  if (typeof crypto === "undefined" || !crypto.subtle) return ""
  const digest = await crypto.subtle.digest("SHA-256", await blob.arrayBuffer())
  return Array.from(new Uint8Array(digest), (b) => b.toString(16).padStart(2, "0")).join("")
}

/** `id -> id of the first earlier row with the same hash`, for rows (in order) that have one. */
export function firstWithSameContent(rows: readonly { id: string; hash: string }[]): Map<string, string> {
  const first = new Map<string, string>()
  const out = new Map<string, string>()
  for (const row of rows) {
    if (!row.hash) continue
    const earlier = first.get(row.hash)
    if (earlier) out.set(row.id, earlier)
    else first.set(row.hash, row.id)
  }
  return out
}
