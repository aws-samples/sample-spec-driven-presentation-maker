// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * Local outline write API — writes `specs/outline.md` for a deck on the filesystem.
 * Local mode only. Mirrors the cloud Lambda `PUT /decks/{id}/specs/outline`.
 */

import fs from "fs"
import { resolveDeckDir } from "@/lib/local/deck-paths"
import { mkdirWithin, resolveWithin } from "@/lib/local/contained"

const OUTLINE_MAX_BYTES = 256 * 1024

export async function PUT(req: Request, { params }: { params: Promise<{ id: string }> }) {
  const { id: deckId } = await params
  const dp = resolveDeckDir(deckId)
  if (!dp || !fs.existsSync(dp)) {
    return Response.json({ error: "Deck not found" }, { status: 404 })
  }

  let content: unknown
  try {
    content = ((await req.json()) as { content?: unknown })?.content
  } catch {
    return Response.json({ error: "Invalid JSON" }, { status: 400 })
  }
  if (typeof content !== "string") return Response.json({ error: "content must be a string" }, { status: 400 })
  if (content.includes("\0")) return Response.json({ error: "content must not contain NUL bytes" }, { status: 400 })
  const bytes = Buffer.byteLength(content, "utf-8")
  if (bytes > OUTLINE_MAX_BYTES) {
    return Response.json({ error: `content exceeds ${OUTLINE_MAX_BYTES} bytes` }, { status: 400 })
  }

  // A `specs` directory or `outline.md` that is a symlink leading out of the deck is refused.
  const outlinePath = mkdirWithin(dp, ["specs"]) && resolveWithin(dp, "specs", "outline.md")
  if (!outlinePath) return Response.json({ error: "Invalid outline path" }, { status: 400 })
  // Temp file + rename: a run_python build reading the outline sees the old or the new one, never half.
  // An outline that exists keeps its permission bits; a new one gets the default.
  const tmp = `${outlinePath}.${process.pid}.${Date.now()}.tmp`
  try {
    const mode = fs.existsSync(outlinePath) ? fs.statSync(outlinePath).mode & 0o7777 : undefined
    fs.writeFileSync(tmp, content, "utf-8")
    if (mode !== undefined) fs.chmodSync(tmp, mode)
    fs.renameSync(tmp, outlinePath)
  } catch (e) {
    fs.rmSync(tmp, { force: true })
    throw e
  }
  return Response.json({ bytes })
}
