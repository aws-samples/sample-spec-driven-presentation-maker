// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * Local Preview File Server — serves deck assets (PNG, JSON, PPTX) from filesystem.
 * URL: /api/preview/{deckId}/{subpath...}
 * Local mode only.
 *
 * HTML is served for exactly three paths, each with a CSP `sandbox` header so the
 * document never runs with this app's origin:
 *   - `output.html`: the reveal.js deck of an HTML deck (`sandbox allow-scripts allow-popups
 *     allow-popups-to-escape-sandbox`: a link it opens loads normally in its tab)
 *   - `preview/<slug>.html`: static slide thumbnails of an HTML deck (`sandbox`, no scripts)
 *   - `compose/block/<slug>_<epoch>_<n>.html`: an HTML block of a PPTX slide
 *     (`sandbox allow-scripts`)
 * Every other `.html` path is 404.
 *
 * Every response carries `nosniff`. Every other file also carries a CSP that turns it into an
 * inert, sandboxed document if a browser ever opens it as one (an SVG opened in a tab, say);
 * a CSP on a response read as an image (`<img>`) or through `fetch()` has no effect.
 */



import fs from "fs"
import path from "path"
import { resolveDeckPath } from "@/lib/local/deck-paths"

const MIME: Record<string, string> = {
  ".png": "image/png",
  ".json": "application/json",
  ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
  ".svg": "image/svg+xml",
}

const HTML_PREVIEW_FILE_RE = /^[a-z0-9][a-z0-9_-]*\.html$/
/** An HTML block of a PPTX slide, `compose/block/<slug>_<epoch>_<n>.html`: `BLOCK_NAME_RE` in shared/artifact_keys.py. */
const BLOCK_FILE_RE = /^([a-z0-9][a-z0-9_-]*)_(\d+)_(\d+)\.html$/

/** The CSP of every non-HTML file. */
const FILE_CSP = "sandbox; default-src 'none'; img-src data:; style-src 'unsafe-inline'"

/** CSP sandbox for an allowed HTML path, or null when the path must not be served. */
function htmlSandbox(rest: string[]): string | null {
  if (rest.length === 1 && rest[0] === "output.html") return "sandbox allow-scripts allow-popups allow-popups-to-escape-sandbox"
  if (rest.length === 2 && rest[0] === "preview" && HTML_PREVIEW_FILE_RE.test(rest[1])) return "sandbox"
  if (rest.length === 3 && rest[0] === "compose" && rest[1] === "block" && BLOCK_FILE_RE.test(rest[2])) return "sandbox allow-scripts"
  return null
}

export async function GET(_req: Request, { params }: { params: Promise<{ path: string[] }> }) {
  const segments = (await params).path
  if (!segments || segments.length < 2) return new Response("Not found", { status: 404 })

  const [deckId, ...rest] = segments
  const filePath = resolveDeckPath(deckId, ...rest)
  if (!filePath) return new Response("Forbidden", { status: 403 })
  if (!fs.existsSync(filePath)) return new Response("Not found", { status: 404 })

  const ext = path.extname(filePath).toLowerCase()
  if (ext === ".html") {
    const sandbox = htmlSandbox(rest)
    if (!sandbox) return new Response("Not found", { status: 404 })
    return new Response(fs.readFileSync(filePath), {
      headers: {
        "Content-Type": "text/html; charset=utf-8",
        "Content-Security-Policy": sandbox,
        "X-Content-Type-Options": "nosniff",
        "Cache-Control": "no-cache",
      },
    })
  }
  const contentType = MIME[ext]
  if (!contentType) return new Response("Not found", { status: 404 })
  const body = fs.readFileSync(filePath)

  return new Response(body, {
    headers: {
      "Content-Type": contentType,
      "Content-Security-Policy": FILE_CSP,
      "X-Content-Type-Options": "nosniff",
      "Cache-Control": "no-cache",
    },
  })
}
