// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * Asset API Service: the asset library routes in both modes.
 *
 * Cloud: `${apiBaseUrl}assets/...` with the Cognito ID token. Local: the same paths under
 * `/api/assets/...` without auth (src/app/api/assets/**). Both answer the same shapes and
 * statuses; a non-2xx answer throws `AssetApiError` with the status and the `error` code.
 */

import { IS_LOCAL } from "@/lib/mode"
import { getApiBaseUrl } from "@/services/deckService"

/** The kind of source an asset comes from (not the asset's own `kind`). */
export type SourceKind = "builtin" | "org" | "user" | "external"
/** The background an asset is made for: "both" is either one. */
export type AssetBackground = "dark" | "light" | "both"
export type AssetFormat = "svg" | "png" | "jpeg"

export interface AssetSanitized {
  changed: boolean
  visual: boolean
  removed: string[]
}

export interface AssetView {
  source: string
  /** The reference key: the routes and the copied reference use it. */
  key: string
  /** The label: the first alias, else the key (built-in aws: "AWS Lambda"). */
  label: string
  /** The other names the asset is found by; the first one is the label. */
  aliases: string[]
  ref: string
  sourceKind: SourceKind
  /** The asset's kind (`rules.kinds`), when set. */
  kind?: string
  /** The background the asset is made for, when set. */
  background?: AssetBackground
  file: string
  format: AssetFormat
  tags: string[]
  description: string
  aspectRatio: number
  editable: boolean
  /** Cloud: 15-minute presigned GET; Local: the file route. */
  url: string
  width?: number
  height?: number
  bytes?: number
  sanitized?: AssetSanitized
  createdAt?: string
  updatedAt?: string
}

export interface SourceRow {
  source: string
  kind: SourceKind
  count: number
  description: string
  enabled: boolean
  editable: boolean
  /** A user source that shares its name with a built-in or organisation source added later. */
  conflict: boolean
  /** A source of a higher layer with the same name is used instead of this one: that layer's kind. */
  shadowedBy?: SourceKind
}

/** The naming rules and limits (`sdpm.knowledge.assets.rules.rules_payload`). */
export interface RulesPayload {
  sourceNamePattern: string
  assetNamePattern: string
  reservedSources: string[]
  maxAssetBytes: number
  maxFilesPerImport: number
  maxTags: number
  maxTagLength: number
  maxDescriptionLength: number
  maxAliasLength: number
  maxAliases: number
  formats: Record<AssetFormat, { contentType: string; ext: string }>
  extensions: string[]
  /** The asset kinds the user can choose. */
  kinds: string[]
  /** The intended backgrounds the user can choose. */
  backgrounds: string[]
}

export interface SourcesResponse {
  sources: SourceRow[]
  rules: RulesPayload
  /** Local only: false while the icon catalog is not installed. */
  catalog_installed?: boolean
}

export interface AssetPage {
  assets: AssetView[]
  total: number
}

/** Who an asset belongs to in search results. */
export type AssetOwner = "user" | "builtin" | "org"

/** One `search_assets` match: `ref` and `owner` always, the rest only when set (`label` only when it differs from the key). */
export interface SearchMatch {
  ref: string
  owner: AssetOwner
  label?: string
  kind?: string
  background?: AssetBackground
  type?: string
  description?: string
  size_hint?: string
  tags?: string[]
  sourceKind?: SourceKind
  url?: string
}

export interface SearchResult {
  query: string
  total: number
  matches: SearchMatch[]
  hint?: { words: Record<string, number>; next: string }
}

export interface SearchResponse {
  results?: SearchResult[]
  /** The assets a `tag_filter` (or another filter without queries) selects. */
  listing?: {
    total: number
    items: { ref: string; label: string; kind?: string; background?: string }[]
    hint?: { next: string }
  }
  sources?: { source: string; owner: AssetOwner; count: number; description?: string; kinds?: string[]; tags?: string[] }[]
  all_disabled?: boolean
  warning?: string
  error?: string
  allowed?: Record<string, string[]>
}

export type RegisterResult =
  | { index: number; status: "available"; asset: AssetView }
  | { index: number; status: "rejected"; code: string; message?: string }

export type UploadSlot =
  | { uploadId: string; ext: string; presignedUrl: string; requiredHeaders: Record<string, string> }
  | { error: string }

export interface UploadRequest {
  ext: string
  size: number
  contentType: string
}

export interface RegisterItem {
  uploadId: string
  ext: string
  /** The reference key (AssetView `key`). */
  key: string
  /** The other names; the first one is the label. Sent only when there is one. */
  aliases?: string[]
  tags: string[]
  description: string
  kind?: string
  background?: string
}

export interface LocalRegisterItem extends RegisterItem {
  file: Blob
}

/** A change to one asset; `kind` / `background` "" clears the value. */
export interface AssetPatch {
  key?: string
  tags?: string[]
  description?: string
  kind?: string
  background?: string
}

/**
 * A failed request. `status` is the HTTP status (0 when the request did not reach the
 * server); `code` is the answer's `error` code when it had one.
 */
export class AssetApiError extends Error {
  readonly status: number
  readonly code: string | null

  constructor(status: number, code: string | null, message?: string) {
    super(message || `Asset request failed: ${code ?? status}`)
    this.name = "AssetApiError"
    this.status = status
    this.code = code
  }
}

/** A failure of the whole request (network error or a server error), not an answer about the items. */
export function isWholeRequestFailure(error: unknown): boolean {
  return !(error instanceof AssetApiError) || error.status === 0 || error.status >= 500
}

async function send(url: string, init: RequestInit): Promise<Response> {
  let response: Response
  try {
    response = await fetch(url, init)
  } catch (e) {
    throw new AssetApiError(0, null, e instanceof Error ? e.message : String(e))
  }
  if (!response.ok) {
    let code: string | null = null
    let message: string | undefined
    try {
      const body = (await response.json()) as { error?: unknown; message?: unknown }
      if (typeof body?.error === "string") code = body.error
      if (typeof body?.message === "string") message = body.message
    } catch { /* not JSON */ }
    throw new AssetApiError(response.status, code, message)
  }
  return response
}

/** Call `assets<path>` in the current mode and parse the JSON answer. */
async function call<T>(idToken: string, path: string, init: { method?: string; json?: unknown } = {}): Promise<T> {
  const headers: Record<string, string> = {}
  if (init.json !== undefined) headers["Content-Type"] = "application/json"
  const options: RequestInit = {
    method: init.method ?? "GET",
    headers,
    ...(init.json !== undefined ? { body: JSON.stringify(init.json) } : {}),
  }
  if (IS_LOCAL) {
    return (await send(`/api/assets${path}`, options)).json()
  }
  const base = await getApiBaseUrl()
  headers.Authorization = `Bearer ${idToken}`
  return (await send(`${base}assets${path}`, options)).json()
}

const seg = encodeURIComponent

function query(params: Record<string, string | number | undefined>): string {
  const search = new URLSearchParams()
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined) search.set(key, String(value))
  }
  const text = search.toString()
  return text ? `?${text}` : ""
}

/** Every source (built-in, own, Local external; disabled ones included) and the rules. */
export function listSources(idToken: string): Promise<SourcesResponse> {
  return call(idToken, "/sources")
}

/** One source's assets by name, a page at a time. */
export function listAssets(
  idToken: string,
  { source, kind = "user", offset, limit }: { source: string; kind?: SourceKind; offset?: number; limit?: number },
): Promise<AssetPage> {
  return call(idToken, query({ source, kind, offset, limit }))
}

/** The reference keys of one of the user's sources ([] when it does not exist yet). */
export async function assetNames(idToken: string, source: string): Promise<string[]> {
  const data = await call<{ names: string[] }>(idToken, `/names${query({ source })}`)
  return data.names
}

/** One tag spelling of a source: how many assets carry it and the newest of their `createdAt`. */
export interface TagCount {
  tag: string
  count: number
  lastUsed: string
}

/** The tags of one of the user's sources with their counts ([] when it does not exist yet). */
export async function assetTags(idToken: string, source: string): Promise<TagCount[]> {
  const data = await call<{ tags: TagCount[] }>(idToken, `/tags${query({ source })}`)
  return data.tags
}

/** What the agent's `search_assets` finds for `q`, each match with `sourceKind` and `url`. */
export function searchAssets(idToken: string, q: string, limit?: number): Promise<SearchResponse> {
  return call(idToken, `/search${query({ q, limit })}`)
}

/** Cloud: one presigned staging PUT per file (1-50), in input order. */
export async function requestUploadUrls(idToken: string, files: UploadRequest[]): Promise<UploadSlot[]> {
  const data = await call<{ uploads: UploadSlot[] }>(idToken, "/upload-url", { method: "POST", json: { files } })
  return data.uploads
}

/** Cloud: PUT one file to its presigned staging URL with the headers the signature covers. */
export async function putToS3(presignedUrl: string, file: Blob, requiredHeaders: Record<string, string>): Promise<void> {
  let response: Response
  try {
    response = await fetch(presignedUrl, { method: "PUT", headers: requiredHeaders, body: file })
  } catch (e) {
    throw new AssetApiError(0, "upload_failed", e instanceof Error ? e.message : String(e))
  }
  if (!response.ok) throw new AssetApiError(response.status, "upload_failed")
}

/** Cloud: register staged uploads into `source` (1-20 items). */
export async function registerAssets(idToken: string, source: string, items: RegisterItem[]): Promise<RegisterResult[]> {
  const data = await call<{ results: RegisterResult[] }>(idToken, "", { method: "POST", json: { source, items } })
  return data.results
}

/**
 * Local: register files into `source` (1-20 items) as one multipart request: a `meta` JSON part
 * `{source, items}` and one `file-<uploadId>` part per item.
 */
export async function registerAssetsLocal(source: string, items: LocalRegisterItem[]): Promise<RegisterResult[]> {
  const form = new FormData()
  const meta = items.map(({ uploadId, ext, key, aliases, tags, description, kind, background }) => ({
    uploadId, ext, key, ...(aliases?.length ? { aliases } : {}), tags, description,
    ...(kind ? { kind } : {}), ...(background ? { background } : {}),
  }))
  form.append("meta", JSON.stringify({ source, items: meta }))
  for (const item of items) form.append(`file-${item.uploadId}`, item.file, `source${item.ext}`)
  const response = await send("/api/assets", { method: "POST", body: form })
  const data = (await response.json()) as { results: RegisterResult[] }
  return data.results
}

/** Rename an asset of the user's source (by its key) and / or change its tags, description, kind and background. */
export async function updateAsset(idToken: string, source: string, key: string, patch: AssetPatch): Promise<AssetView> {
  const data = await call<{ asset: AssetView }>(idToken, `/items/${seg(source)}/${seg(key)}`, { method: "PATCH", json: patch })
  return data.asset
}

/** Delete one asset by its key; `sourceEmptied` is true when it was the source's last one. */
export function deleteAsset(idToken: string, source: string, key: string): Promise<{ deleted: string; sourceEmptied: boolean }> {
  return call(idToken, `/items/${seg(source)}/${seg(key)}`, { method: "DELETE" })
}

/** Delete one of the user's sources with every asset in it. */
export function deleteSource(idToken: string, source: string): Promise<{ deleted: string; count: number }> {
  return call(idToken, `/sources/${seg(source)}`, { method: "DELETE" })
}

/** Enable or disable a source for the agent's search; answers the disabled list. */
export async function setSourceEnabled(idToken: string, source: string, enabled: boolean): Promise<string[]> {
  const data = await call<{ disabled: string[] }>(idToken, "/sources/enable", { method: "POST", json: { source, enabled } })
  return data.disabled
}
