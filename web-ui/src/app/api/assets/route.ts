// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * Local asset library: GET one source's assets, POST (multipart) to register files.
 *
 * POST body: a `meta` JSON part `{source, items: [{uploadId, ext, key, aliases?, tags, description, kind?,
 * background?}]}` (1-20 items; `key` is the reference key, `aliases` the other names, the first one the label) and one
 * `file-<uploadId>` part per item. The files go to a private temp
 * directory that is always removed once the engine has answered.
 */
import fs from "fs"
import os from "os"
import path from "path"
import { runOp } from "@/lib/local/assetEngine"
import {
  MAX_REGISTER_ITEMS, answer, assetError, engineFailure, queryInt, querySource, rejection,
} from "@/lib/local/assetRoutes"
import { rejectCrossSite } from "@/lib/local/requestGuard"

const KINDS = new Set(["builtin", "org", "user", "external"])
const UPLOAD_ID_RE = /^[0-9a-f]{32}$/

export async function GET(req: Request) {
  const url = new URL(req.url)
  const source = querySource(url)
  const kind = url.searchParams.get("kind") || "user"
  const offset = queryInt(url, "offset", 0, 0, null)
  const limit = queryInt(url, "limit", 100, 1, 200)
  if (offset === null || limit === null) return assetError("invalid_request", "offset must be >= 0 and limit 1-200")
  if (source === null || !KINDS.has(kind)) {
    return assetError("invalid_request", "source (1-200 characters) and kind (builtin | org | user | external) are required")
  }
  return answer("list", () => runOp("list", { source, kind, offset, limit }))
}

interface MetaItem {
  uploadId: string
  ext: unknown
  key: unknown
  aliases?: unknown
  tags: unknown
  description: unknown
  kind?: unknown
  background?: unknown
}

function parseMeta(raw: FormDataEntryValue | null): { source: unknown; items: MetaItem[] } | null {
  if (typeof raw !== "string") return null
  let meta: unknown
  try { meta = JSON.parse(raw) } catch { return null }
  if (!meta || typeof meta !== "object") return null
  const { source, items } = meta as { source?: unknown; items?: unknown }
  if (!Array.isArray(items) || items.length < 1 || items.length > MAX_REGISTER_ITEMS) return null
  for (const item of items) {
    if (!item || typeof item !== "object") return null
    const id = (item as { uploadId?: unknown }).uploadId
    if (typeof id !== "string" || !UPLOAD_ID_RE.test(id)) return null
  }
  return { source, items: items as MetaItem[] }
}

export async function POST(req: Request) {
  const refused = rejectCrossSite(req)
  if (refused) return refused
  let form: FormData
  try {
    form = await req.formData()
  } catch {
    return assetError("invalid_request", "The body must be multipart form data")
  }
  const meta = parseMeta(form.get("meta"))
  if (!meta) return assetError("invalid_request", `meta must list 1-${MAX_REGISTER_ITEMS} items with a 32-digit hex uploadId`)
  const files: Blob[] = []
  for (const item of meta.items) {
    const part = form.get(`file-${item.uploadId}`)
    if (!(part instanceof Blob)) return assetError("invalid_request", "Each item needs its file part")
    files.push(part)
  }

  let tmp: string | null = null
  try {
    tmp = await fs.promises.mkdtemp(path.join(os.tmpdir(), "sdpm-assets-"))
    const items = []
    for (const [i, item] of meta.items.entries()) {
      // The file name holds no request input; the engine takes the extension from `ext`.
      const file = path.join(tmp, `${i}.upload`)
      await fs.promises.writeFile(file, Buffer.from(await files[i].arrayBuffer()), { mode: 0o600 })
      items.push({
        path: file, uploadId: item.uploadId, ext: item.ext, key: item.key,
        ...(item.aliases !== undefined ? { aliases: item.aliases } : {}),
        tags: item.tags, description: item.description,
        ...(item.kind !== undefined ? { kind: item.kind } : {}),
        ...(item.background !== undefined ? { background: item.background } : {}),
      })
    }
    const result = await runOp<{ results: Record<string, unknown>[] }>("register", { source: meta.source, items })
    if (!result.ok) return rejection(result.error)
    return Response.json({ results: result.value.results.map((r, index) => ({ index, ...r })) })
  } catch (error) {
    return engineFailure("register", error)
  } finally {
    if (tmp) await fs.promises.rm(tmp, { recursive: true, force: true })
  }
}
