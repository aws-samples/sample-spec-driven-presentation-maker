// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * Local asset library: serve one asset file (thumbnails and originals), GET only.
 *
 * The directory comes from the engine's `source_dirs` by an exact `${kind}/${source}` match;
 * no path is built from the source string. The file must stay inside that directory
 * (symlinks included) and be an SVG, PNG or JPEG. The headers keep a directly opened file
 * from running script on the app's origin and stop other origins from probing for assets.
 */
import fs from "fs"
import { sourceDirs } from "@/lib/local/assetEngine"
import { engineFailure } from "@/lib/local/assetRoutes"
import { resolveWithin } from "@/lib/local/contained"

const KINDS = new Set(["builtin", "org", "user", "external"])
const CONTENT_TYPES: Record<string, string> = {
  ".svg": "image/svg+xml",
  ".png": "image/png",
  ".jpg": "image/jpeg",
  ".jpeg": "image/jpeg",
}
const MAX_SOURCE_LENGTH = 200

function notFound(): Response {
  return new Response("Not found", { status: 404, headers: { "X-Content-Type-Options": "nosniff" } })
}

type Params = { params: Promise<{ kind: string; source: string; file: string[] }> }

export async function GET(_req: Request, { params }: Params) {
  const { kind, source, file } = await params
  if (!KINDS.has(kind) || !source || source.length > MAX_SOURCE_LENGTH) return notFound()
  if (!Array.isArray(file) || file.length === 0) return notFound()
  if (file.some((s) => !s || s === "." || s === ".." || /[\\/\0]/.test(s))) return notFound()
  const last = file[file.length - 1]
  const dot = last.lastIndexOf(".")
  const contentType = dot > 0 ? CONTENT_TYPES[last.slice(dot).toLowerCase()] : undefined
  if (!contentType) return notFound()

  let dirs: Record<string, string>
  try {
    dirs = await sourceDirs()
  } catch (error) {
    return engineFailure("source_dirs", error)
  }
  const key = `${kind}/${source}`
  if (!Object.prototype.hasOwnProperty.call(dirs, key)) return notFound()
  const target = resolveWithin(dirs[key], ...file)
  if (!target) return notFound()
  let data: Buffer
  try {
    if (!fs.statSync(target).isFile()) return notFound()
    data = fs.readFileSync(target)
  } catch {
    return notFound()
  }
  return new Response(new Uint8Array(data), {
    headers: {
      "Content-Type": contentType,
      "X-Content-Type-Options": "nosniff",
      "Content-Security-Policy": "default-src 'none'; img-src data:; style-src 'unsafe-inline'; sandbox",
      "Content-Disposition": "attachment",
      "Cache-Control": "private, max-age=60",
      "Cross-Origin-Resource-Policy": "same-origin",
    },
  })
}
