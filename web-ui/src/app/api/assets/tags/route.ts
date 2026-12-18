// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/** Local asset library: the tags of one user source with their counts ([] when it does not exist yet). */
import { runOp } from "@/lib/local/assetEngine"
import { answer, assetError, querySource } from "@/lib/local/assetRoutes"

export async function GET(req: Request) {
  const source = querySource(new URL(req.url))
  if (source === null) return assetError("invalid_request", "source (1-200 characters) is required")
  return answer("tags", () => runOp("tags", { source }))
}
