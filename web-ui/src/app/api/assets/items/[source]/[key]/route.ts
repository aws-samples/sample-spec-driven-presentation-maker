// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * Local asset library: one asset of a user source, by its reference key.
 * PATCH `{key?, tags?, description?, kind?, background?}` → `{asset}` (`kind` / `background` ""
 * clears the value); DELETE → `{deleted: "source/key", sourceEmptied}`.
 */
import { clearDisabled, runOp } from "@/lib/local/assetEngine"
import { answer, assetError, jsonBody } from "@/lib/local/assetRoutes"
import { rejectCrossSite } from "@/lib/local/requestGuard"

type Params = { params: Promise<{ source: string; key: string }> }

const FIELDS = ["key", "tags", "description", "kind", "background"] as const
type Field = (typeof FIELDS)[number]

export async function PATCH(req: Request, { params }: Params) {
  const refused = rejectCrossSite(req, { requireJson: true })
  if (refused) return refused
  const { source, key } = await params
  const body = await jsonBody(req)
  const patch = (body && typeof body === "object" ? body : {}) as Partial<Record<Field, unknown>>
  const given = (field: Field) => patch[field] !== undefined && patch[field] !== null
  if (!body || typeof body !== "object" || !FIELDS.some(given)) {
    return assetError("invalid_request", "Give key, tags, description, kind or background")
  }
  return answer("update", () => runOp("update", {
    source,
    key,
    ...(given("key") ? { new_key: patch.key } : {}),
    ...(given("tags") ? { tags: patch.tags } : {}),
    ...(given("description") ? { description: patch.description } : {}),
    ...(given("kind") ? { kind: patch.kind } : {}),
    ...(given("background") ? { background: patch.background } : {}),
  }))
}

export async function DELETE(req: Request, { params }: Params) {
  const refused = rejectCrossSite(req)
  if (refused) return refused
  const { source, key } = await params
  return answer(
    "delete_asset",
    () => runOp<{ source_emptied: boolean }>("delete_asset", { source, key }),
    (value) => {
      if (value.source_emptied) clearDisabled(source)
      return { deleted: `${source}/${key}`, sourceEmptied: value.source_emptied }
    },
  )
}
