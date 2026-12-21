// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/** Local Builtin Template Note API — per-user notes stored in state.json.
 *
 * Mirrors the cloud `PATCH /templates/builtin/<name>` endpoint. Notes live in
 * their own `builtin_template_notes` section (see getBuiltinTemplateNotes), which
 * servers/local and the L1 CLI read through sdpm.config.get_builtin_template_notes.
 * A note can go on a built-in or an organisation template: the name must resolve
 * (`sdpm.library_cli` `locate`) to one of those layers.
 */
import { libraryFailure, runLibrary } from "@/lib/local/libraryEngine"
import { setBuiltinTemplateNote } from "@/lib/local/sdpmPaths"

const NOTE_KINDS = new Set(["builtin", "org"])

export async function PATCH(req: Request, { params }: { params: Promise<{ name: string }> }) {
  const { name } = await params
  const body = await req.json() as { description?: string }

  if (typeof body.description !== "string") {
    return Response.json({ error: "Description must be a string" }, { status: 400 })
  }
  if (!/^[a-zA-Z0-9_\-\s.()]+$/.test(name)) {
    return Response.json({ error: "Invalid template name" }, { status: 400 })
  }

  let kind: string | null
  try {
    const result = await runLibrary<{ kind: string; path: string } | null>("locate", { type: "template", name })
    kind = result.ok && result.value ? result.value.kind : null
  } catch (error) {
    return libraryFailure("locate", error)
  }
  if (kind === null || !NOTE_KINDS.has(kind)) {
    return Response.json({ error: "Template not found" }, { status: 404 })
  }

  const description = body.description.trim()
  setBuiltinTemplateNote(name, description)

  return Response.json({ updated: name, description })
}
