// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * Local Style Detail API — returns a single style, found by `sdpm.library_cli` `locate`
 * (user, then organisation, then built-in): `fullHtml` is the stored file (Export / Copy),
 * `html` the display copy with the referenced catalog icons drawn in.
 */
import fs from "fs"
import path from "path"
import { libraryFailure, runLibrary } from "@/lib/local/libraryEngine"
import { resolveWithin } from "@/lib/local/contained"
import { inlineStyleIcons } from "@/lib/local/styleIcons"

export async function GET(_req: Request, { params }: { params: Promise<{ name: string }> }) {
  const { name } = await params
  if (!/^[a-zA-Z0-9_-]+$/.test(name)) return Response.json({ fullHtml: "" }, { status: 400 })

  let found: { kind: string; path: string } | null
  try {
    const result = await runLibrary<{ kind: string; path: string } | null>("locate", { type: "style", name })
    if (!result.ok) return Response.json({ fullHtml: "" }, { status: 400 })
    found = result.value
  } catch (error) {
    return libraryFailure("locate", error)
  }
  // The file must still be inside the directory the library named (symlinks included).
  const filePath = found ? resolveWithin(path.dirname(found.path), path.basename(found.path)) : null
  if (!filePath || !fs.existsSync(filePath)) return Response.json({ fullHtml: "" }, { status: 404 })
  const fullHtml = fs.readFileSync(filePath, "utf-8")
  const [html] = await inlineStyleIcons([fullHtml])
  return Response.json({ fullHtml, html })
}
