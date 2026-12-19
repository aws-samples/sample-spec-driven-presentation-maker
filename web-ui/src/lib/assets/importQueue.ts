// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * Save the import tray's rows (design §8.3 "保存と状態表示").
 *
 * States: queued → uploading (Cloud) → checking → available | rejected.
 *
 * - Cloud: 50 rows at a time. `POST /assets/upload-url` for the rows not staged yet, presigned
 *   PUTs 4 at a time, then `POST /assets` per destination source in chunks of at most 20 rows and
 *   40 MiB, 2 at a time; then the next 50 rows.
 * - Local: multipart `POST /api/assets` per destination source in chunks of at most 20 rows and
 *   8 MiB, one at a time. Each row's `uploadId` is made when it enters the tray and never changes.
 * - A whole-request failure (network error or status >= 500) waits 5 s and resends the same
 *   chunk with the same `uploadId`s once; if that fails too, `GET /assets/names` marks the rows
 *   whose names now exist as available and the rest `storage_error`.
 * - Cloud `upload_missing`: once per row per save, the row is presigned and uploaded again with
 *   a new `uploadId` and goes into the next registration.
 * - A row whose last server answer was a per-item result (the server has removed its staging
 *   object) is presigned and uploaded again on the next save; only the automatic resend after a
 *   whole-request failure reuses the old `uploadId`.
 */
import * as assetService from "@/services/assetService"
import {
  AssetApiError,
  isWholeRequestFailure,
  type AssetView,
  type RegisterItem,
  type RegisterResult,
  type UploadRequest,
  type UploadSlot,
} from "@/services/assetService"

export type RowState = "queued" | "uploading" | "checking" | "available" | "rejected"

export interface QueueRow {
  /** Stable id of the tray row. */
  id: string
  file: Blob
  /** Lowercased extension (`.svg`, `.png`, `.jpg`, `.jpeg`). */
  ext: string
  /** The reference key. */
  name: string
  /** The name field's value: always present, may equal the key. Saved as the first alias. */
  displayName: string
  /** Further aliases (from a v2 manifest), saved after the name field's value. */
  extraAliases: string[]
  source: string
  tags: string[]
  description: string
  /** The asset kind (one of `rules.kinds`); "" = not set. */
  kind: string
  /** The intended background (one of `rules.backgrounds`); "" = not set. */
  background: string
  state: RowState
  /** Local: made when the row enters the tray. Cloud: the latest upload-url answer. */
  uploadId?: string
  /** Cloud: the staging object of `uploadId` is believed to exist (PUT done, no per-item answer since). */
  staged?: boolean
  /** Reject code when `state` is rejected. */
  code?: string
  /** The stored asset when the answer carried it (missing when a names lookup found it). */
  asset?: AssetView
}

export const CLOUD_BATCH = 50
export const PUT_CONCURRENCY = 4
export const REGISTER_CONCURRENCY = 2
export const CHUNK_ROWS = 20
export const CLOUD_CHUNK_BYTES = 40 * 1024 * 1024
export const LOCAL_CHUNK_BYTES = 8 * 1024 * 1024
export const RESEND_DELAY_MS = 5_000

/** Content types by extension; never `File.type` (ZIP entries have none, some OSes leave SVG empty). */
const CONTENT_TYPES: Record<string, string> = {
  ".svg": "image/svg+xml",
  ".png": "image/png",
  ".jpg": "image/jpeg",
  ".jpeg": "image/jpeg",
}

export function contentTypeFor(ext: string): string {
  return CONTENT_TYPES[ext.toLowerCase()] ?? "application/octet-stream"
}

/** A 32-digit hex `uploadId` for a Local row. */
export function newUploadId(): string {
  return crypto.randomUUID().replace(/-/g, "")
}

/** The routes the queue calls; tests pass fakes. */
export interface QueueApi {
  requestUploadUrls(files: UploadRequest[]): Promise<UploadSlot[]>
  putToS3(presignedUrl: string, file: Blob, requiredHeaders: Record<string, string>): Promise<void>
  register(source: string, rows: QueueRow[]): Promise<RegisterResult[]>
  assetNames(source: string): Promise<string[]>
}

export interface SaveOptions {
  mode: "cloud" | "local"
  api: QueueApi
  /** Called after every change of a row (the row is updated in place). */
  onUpdate?: (row: QueueRow) => void
  sleep?: (ms: number) => Promise<void>
}

export interface SaveSummary {
  ok: number
  ng: number
}

/**
 * The aliases a row is saved with: the name field's value, then `extraAliases`, empties left out.
 * Later entries equal to the key are dropped (the first one decides the label), and `[key]` alone
 * is sent as nothing (the label is the key either way). The only place that compares with the key.
 */
function registerAliases(r: QueueRow): string[] {
  const values = [r.displayName, ...r.extraAliases].filter((v) => v !== "")
  const aliases = values.filter((v, i) => i === 0 || v !== r.name)
  return aliases.length === 1 && aliases[0] === r.name ? [] : aliases
}

/** The service calls for the current mode. */
export function defaultApi(mode: "cloud" | "local", idToken: string): QueueApi {
  const items = (rows: QueueRow[]): RegisterItem[] =>
    rows.map((r) => {
      const aliases = registerAliases(r)
      return {
        uploadId: r.uploadId!, ext: r.ext, key: r.name,
        ...(aliases.length ? { aliases } : {}),
        tags: r.tags, description: r.description,
        ...(r.kind ? { kind: r.kind } : {}),
        ...(r.background ? { background: r.background } : {}),
      }
    })
  return {
    requestUploadUrls: (files) => assetService.requestUploadUrls(idToken, files),
    putToS3: assetService.putToS3,
    register: mode === "local"
      ? (source, rows) => assetService.registerAssetsLocal(source, items(rows).map((item, i) => ({ ...item, file: rows[i].file })))
      : (source, rows) => assetService.registerAssets(idToken, source, items(rows)),
    assetNames: (source) => assetService.assetNames(idToken, source),
  }
}

/** Run `tasks` with at most `limit` running at once. */
async function pool<T>(items: T[], limit: number, task: (item: T) => Promise<void>): Promise<void> {
  let next = 0
  const workers = Array.from({ length: Math.min(limit, items.length) }, async () => {
    while (next < items.length) {
      const item = items[next++]
      await task(item)
    }
  })
  await Promise.all(workers)
}

/** Rows grouped by destination source, then cut into chunks of `CHUNK_ROWS` rows and `maxBytes`. */
export function chunkRows(rows: QueueRow[], maxBytes: number): QueueRow[][] {
  const bySource = new Map<string, QueueRow[]>()
  for (const row of rows) {
    const list = bySource.get(row.source) ?? []
    list.push(row)
    bySource.set(row.source, list)
  }
  const chunks: QueueRow[][] = []
  for (const list of bySource.values()) {
    let chunk: QueueRow[] = []
    let bytes = 0
    for (const row of list) {
      if (chunk.length > 0 && (chunk.length >= CHUNK_ROWS || bytes + row.file.size > maxBytes)) {
        chunks.push(chunk)
        chunk = []
        bytes = 0
      }
      chunk.push(row)
      bytes += row.file.size
    }
    if (chunk.length > 0) chunks.push(chunk)
  }
  return chunks
}

const defaultSleep = (ms: number) => new Promise<void>((resolve) => setTimeout(resolve, ms))

function errorCode(error: unknown): string {
  return error instanceof AssetApiError && error.code ? error.code : "storage_error"
}

/**
 * Save `rows` (rows already available are left alone). Rows change in place; `onUpdate`
 * sees every change. Resolves when every row is available or rejected.
 */
export async function saveRows(rows: QueueRow[], options: SaveOptions): Promise<SaveSummary> {
  const { mode, api } = options
  const sleep = options.sleep ?? defaultSleep
  const set = (row: QueueRow, change: Partial<QueueRow>) => {
    Object.assign(row, change)
    if (change.state && change.state !== "rejected") delete row.code
    options.onUpdate?.(row)
  }
  const reject = (row: QueueRow, code: string) => set(row, { state: "rejected", code })

  const todo = rows.filter((r) => r.state !== "available")
  // The upload_missing recovery budget: one per row per save.
  const recovered = new Set<string>()
  for (const row of todo) {
    if (mode === "local" && !row.uploadId) row.uploadId = newUploadId()
    set(row, { state: "queued", asset: undefined })
  }

  const applyResults = (chunk: QueueRow[], results: RegisterResult[], retry: QueueRow[]) => {
    const byIndex = new Map(results.map((r) => [r.index, r]))
    chunk.forEach((row, i) => {
      const result = byIndex.get(i) ?? results[i]
      // Every per-item answer removes the staging object on the server.
      row.staged = false
      if (!result) return reject(row, "unknown")
      if (result.status === "available") return set(row, { state: "available", asset: result.asset })
      if (mode === "cloud" && result.code === "upload_missing" && !recovered.has(row.id)) {
        recovered.add(row.id)
        set(row, { state: "queued" })
        retry.push(row)
        return
      }
      reject(row, result.code)
    })
  }

  /** One registration request with the resend and the names lookup of a whole-request failure. */
  const registerChunk = async (chunk: QueueRow[], retry: QueueRow[]) => {
    const source = chunk[0].source
    for (const row of chunk) set(row, { state: "checking" })
    for (let attempt = 0; attempt < 2; attempt++) {
      if (attempt > 0) await sleep(RESEND_DELAY_MS)
      try {
        applyResults(chunk, await api.register(source, chunk), retry)
        return
      } catch (error) {
        if (!isWholeRequestFailure(error)) {
          // The whole batch was refused before anything was stored (e.g. source_reserved).
          for (const row of chunk) reject(row, errorCode(error))
          return
        }
      }
    }
    let names: Set<string>
    try {
      names = new Set(await api.assetNames(source))
    } catch {
      for (const row of chunk) reject(row, "storage_error")
      return
    }
    for (const row of chunk) {
      if (names.has(row.name)) {
        row.staged = false
        set(row, { state: "available" })
      } else {
        reject(row, "storage_error")
      }
    }
  }

  if (mode === "local") {
    for (const chunk of chunkRows(todo, LOCAL_CHUNK_BYTES)) await registerChunk(chunk, [])
  } else {
    const pending = [...todo]
    while (pending.length > 0) {
      const batch = pending.splice(0, CLOUD_BATCH)
      const retry: QueueRow[] = []
      await uploadBatch(batch, api, set, reject)
      const ready = batch.filter((r) => r.state === "uploading" || r.state === "queued")
      await pool(chunkRows(ready, CLOUD_CHUNK_BYTES), REGISTER_CONCURRENCY, (chunk) => registerChunk(chunk, retry))
      pending.unshift(...retry)
    }
  }

  const ok = todo.filter((r) => r.state === "available").length
  return { ok, ng: todo.length - ok }
}

/** Cloud: presign and PUT the rows of one batch that are not staged; failures reject the row. */
async function uploadBatch(
  batch: QueueRow[],
  api: QueueApi,
  set: (row: QueueRow, change: Partial<QueueRow>) => void,
  reject: (row: QueueRow, code: string) => void,
): Promise<void> {
  const needUpload = batch.filter((r) => !r.staged || !r.uploadId)
  if (needUpload.length === 0) return
  for (const row of needUpload) set(row, { state: "uploading" })
  let slots: UploadSlot[]
  try {
    slots = await api.requestUploadUrls(
      needUpload.map((r) => ({ ext: r.ext, size: r.file.size, contentType: contentTypeFor(r.ext) })),
    )
  } catch (error) {
    // 429 answers quota_exceeded for the whole batch.
    for (const row of needUpload) reject(row, errorCode(error))
    return
  }
  const uploads: { row: QueueRow; slot: Extract<UploadSlot, { uploadId: string }> }[] = []
  needUpload.forEach((row, i) => {
    const slot = slots[i]
    if (!slot) return reject(row, "unknown")
    if ("error" in slot) return reject(row, slot.error)
    // The server's uploadId and lowercased ext are sent back as they are.
    set(row, { uploadId: slot.uploadId, ext: slot.ext, staged: false })
    uploads.push({ row, slot })
  })
  await pool(uploads, PUT_CONCURRENCY, async ({ row, slot }) => {
    try {
      await api.putToS3(slot.presignedUrl, row.file, slot.requiredHeaders)
      set(row, { staged: true })
    } catch {
      reject(row, "upload_failed")
    }
  })
}
