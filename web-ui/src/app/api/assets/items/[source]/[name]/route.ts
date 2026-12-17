// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * Local asset library: one asset of a user source.
 * PATCH `{name?, tags?, description?}` → `{asset}`; DELETE → `{deleted: "source/name", sourceEmptied}`.
 */
import { clearDisabled, runOp } from "@/lib/local/assetEngine"
import { answer, assetError, jsonBody } from "@/lib/local/assetRoutes"
import { rejectCrossSite } from "@/lib/local/requestGuard"

type Params = { params: Promise<{ source: string; name: string }> }

export async function PATCH(req: Request, { params }: Params) {
  const refused = rejectCrossSite(req, { requireJson: true })
  if (refused) return refused
  const { source, name } = await params
  const body = await jsonBody(req)
  const patch = (body && typeof body === "object" ? body : {}) as { name?: unknown; tags?: unknown; description?: unknown }
  const given = (key: "name" | "tags" | "description") => patch[key] !== undefined && patch[key] !== null
  if (!body || typeof body !== "object" || !(given("name") || given("tags") || given("description"))) {
    return assetError("invalid_request", "Give name, tags or description")
  }
  return answer("update", () => runOp("update", {
    source,
    name,
    ...(given("name") ? { new_name: patch.name } : {}),
    ...(given("tags") ? { tags: patch.tags } : {}),
    ...(given("description") ? { description: patch.description } : {}),
  }))
}

export async function DELETE(req: Request, { params }: Params) {
  const refused = rejectCrossSite(req)
  if (refused) return refused
  const { source, name } = await params
  return answer(
    "delete_asset",
    () => runOp<{ source_emptied: boolean }>("delete_asset", { source, name }),
    (value) => {
      if (value.source_emptied) clearDisabled(source)
      return { deleted: `${source}/${name}`, sourceEmptied: value.source_emptied }
    },
  )
}
