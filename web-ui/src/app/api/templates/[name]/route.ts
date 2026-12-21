// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * Local Template Download API — serves the .pptx a name resolves to, found by
 * `sdpm.library_cli` `locate` (user, then organisation, then built-in).
 */
import fs from "fs"
import path from "path"
import { libraryFailure, runLibrary } from "@/lib/local/libraryEngine"
import { resolveWithin } from "@/lib/local/contained"

export async function GET(_req: Request, { params }: { params: Promise<{ name: string }> }) {
  const { name } = await params
  const filename = name.endsWith(".pptx") ? name : `${name}.pptx`
  // Validate filename contains no path separators
  if (path.basename(filename) !== filename) {
    return Response.json({ error: "Template not found" }, { status: 404 })
  }

  let found: { kind: string; path: string } | null
  try {
    const result = await runLibrary<{ kind: string; path: string } | null>("locate", { type: "template", name: filename })
    found = result.ok ? result.value : null
  } catch (error) {
    return libraryFailure("locate", error)
  }
  // The file must still be inside the directory the library named (symlinks included).
  const filePath = found ? resolveWithin(path.dirname(found.path), path.basename(found.path)) : null
  if (!filePath || !fs.existsSync(filePath)) {
    return Response.json({ error: "Template not found" }, { status: 404 })
  }
  const data = fs.readFileSync(filePath)
  return new Response(data, {
    headers: {
      "Content-Type": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
      "Content-Disposition": `attachment; filename="${path.basename(filePath)}"`,
    },
  })
}
