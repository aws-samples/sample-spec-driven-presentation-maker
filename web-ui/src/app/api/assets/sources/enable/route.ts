// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/** Local asset library: enable or disable a source for search. Body `{source, enabled}`; answers `{disabled}`. */
import { setSourceEnabled } from "@/lib/local/assetEngine"
import { MAX_QUERY_LENGTH, answer, assetError, jsonBody } from "@/lib/local/assetRoutes"
import { rejectCrossSite } from "@/lib/local/requestGuard"

export async function POST(req: Request) {
  const refused = rejectCrossSite(req, { requireJson: true })
  if (refused) return refused
  const body = await jsonBody(req)
  const { source, enabled } = (body && typeof body === "object" ? body : {}) as { source?: unknown; enabled?: unknown }
  if (typeof source !== "string" || source.length < 1 || source.length > MAX_QUERY_LENGTH || typeof enabled !== "boolean") {
    return assetError("invalid_request", "source and enabled are required")
  }
  return answer("enable", () => setSourceEnabled(source, enabled))
}
