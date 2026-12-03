// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/** Local User Guide API — delete or rename a guide of the user's own. */
import fs from "fs"
import { getUserGuidesDir } from "@/lib/local/sdpmPaths"
import { resolveWithin } from "@/lib/local/contained"
import { isGuideName, isReservedGuideName, RESERVED_GUIDES } from "@/lib/local/guideName"

export async function DELETE(_req: Request, { params }: { params: Promise<{ name: string }> }) {
  const { name } = await params
  if (!isGuideName(name)) {
    return Response.json({ error: "invalid guide name" }, { status: 400 })
  }

  // resolveWithin, like the sibling POST: a symlink leading out of the directory is refused.
  const filePath = resolveWithin(getUserGuidesDir(), `${name}.md`)
  if (!filePath) {
    return Response.json({ error: "invalid guide name" }, { status: 400 })
  }
  if (!fs.existsSync(filePath)) {
    return Response.json({ error: "guide not found" }, { status: 404 })
  }

  fs.unlinkSync(filePath)
  return Response.json({ deleted: name })
}

export async function PATCH(req: Request, { params }: { params: Promise<{ name: string }> }) {
  const { name } = await params
  const { newName } = await req.json() as { newName: string }

  if (!isGuideName(name) || !isGuideName(newName)) {
    return Response.json({ error: "invalid guide name (no dots or separators)" }, { status: 400 })
  }
  if (isReservedGuideName(newName)) {
    return Response.json(
      { error: `${newName} is the deck or slide format, or the checks — a guide of your own cannot take its name. Reserved: ${RESERVED_GUIDES.join(", ")}` },
      { status: 400 },
    )
  }

  const dir = getUserGuidesDir()
  const oldPath = resolveWithin(dir, `${name}.md`)
  const newPath = resolveWithin(dir, `${newName}.md`)
  if (!oldPath || !newPath) {
    return Response.json({ error: "invalid guide name" }, { status: 400 })
  }

  if (!fs.existsSync(oldPath)) {
    return Response.json({ error: "guide not found" }, { status: 404 })
  }
  if (fs.existsSync(newPath)) {
    return Response.json({ error: "a guide with that name already exists" }, { status: 409 })
  }

  // No pin bookkeeping: guides have no pins.
  fs.renameSync(oldPath, newPath)
  return Response.json({ renamed: { from: name, to: newName } })
}
