// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/** Local asset library: delete one user source with every asset in it. Answers `{deleted, count}`. */
import { clearDisabled, runOp } from "@/lib/local/assetEngine"
import { answer } from "@/lib/local/assetRoutes"
import { rejectCrossSite } from "@/lib/local/requestGuard"

export async function DELETE(req: Request, { params }: { params: Promise<{ source: string }> }) {
  const refused = rejectCrossSite(req)
  if (refused) return refused
  const { source } = await params
  return answer(
    "delete_source",
    () => runOp<{ count: number; source_emptied: boolean }>("delete_source", { source }),
    (value) => {
      if (value.source_emptied) clearDisabled(source)
      return { deleted: source, count: value.count }
    },
  )
}
