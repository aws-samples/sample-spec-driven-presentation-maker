// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/** Local asset library: what the agent's `search_assets` finds, each match with `kind` and `url`. */
import { runOp } from "@/lib/local/assetEngine"
import { MAX_QUERY_LENGTH, answer, assetError, queryInt } from "@/lib/local/assetRoutes"

export async function GET(req: Request) {
  const url = new URL(req.url)
  const q = url.searchParams.get("q") ?? ""
  const limit = queryInt(url, "limit", 20, 1, 50)
  if (limit === null) return assetError("invalid_request", "limit must be 1-50")
  if (q.length > MAX_QUERY_LENGTH) return assetError("invalid_request", "q is at most 200 characters")
  return answer("search", () => runOp("search", { q, limit }))
}
