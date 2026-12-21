// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * Reject codes of the asset routes, turned into translation keys (`assetRejects.<code>`).
 *
 * The first codes mirror `sdpm.knowledge.assets.rules.REJECT_CODES` in the same order
 * (tests/test_asset_reject_codes.py reads this file and fails when the two differ);
 * `upload_failed` (a staging PUT failed in the browser) and `unknown` are the Web UI's own.
 * The server's English `message` is never shown: the code is.
 */

export const REJECT_CODES = [
  "unsupported_type",
  "extension_mismatch",
  "too_large",
  "image_invalid",
  "too_many_pixels",
  "svg_invalid",
  "svg_active_content",
  "svg_external_css",
  "name_invalid",
  "source_invalid",
  "source_reserved",
  "source_taken",
  "name_taken",
  "tags_invalid",
  "description_too_long",
  "quota_exceeded",
  "upload_missing",
  "storage_error",
  "busy",
  "read_only",
  "not_found",
  "invalid_request",
  "upload_failed",
  "unknown",
] as const

export type RejectCode = (typeof REJECT_CODES)[number]

const KNOWN = new Set<string>(REJECT_CODES)

/** Codes a user can fix by editing the row and saving again (design §8.3). */
export const RETRYABLE_CODES: ReadonlySet<string> = new Set([
  "name_taken", "name_invalid", "tags_invalid", "description_too_long",
  "upload_missing", "upload_failed", "storage_error", "busy",
])

/** The translation key for a reject code; an unknown code gets the generic text. */
export function rejectKey(code: string | null | undefined): `assetRejects.${RejectCode}` {
  return `assetRejects.${code && KNOWN.has(code) ? (code as RejectCode) : "unknown"}`
}
