// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * Initial values of the import tray rows, without AI (design §8.3 "初期値"): names and sources
 * slugified from file and folder names, tags from sub folders, an sdpm manifest.json's tags and
 * descriptions, and `-2`, `-3` suffixes against names already taken. Limits come from the
 * `rules` of `GET /assets/sources`; the user still edits every value before saving.
 */
import type { RulesPayload } from "@/services/assetService"
import type { CollectedFile } from "@/lib/assets/collectFiles"

/** Longest asset name (`ASSET_NAME_RE`: 1-64 characters). */
export const MAX_NAME_LENGTH = 64
/** Longest source name (`SOURCE_NAME_RE`: 1-32 characters). */
export const MAX_SOURCE_LENGTH = 32
/** Source of single files and pastes when the user has none yet. */
export const FALLBACK_SOURCE = "my-assets"

// eslint-disable-next-line no-control-regex
const CONTROL = /[\u0000-\u001f\u007f-\u009f]/g

/** An asset name from a file stem: NFKC, lowercase, `[a-z0-9_-]` only, cut to 64, no `-`/`_` at the ends. */
export function slugifyName(stem: string): string {
  return stem
    .normalize("NFKC")
    .toLowerCase()
    .replace(/[^a-z0-9_-]/g, "-")
    .replace(/-+/g, "-")
    .slice(0, MAX_NAME_LENGTH)
    .replace(/^[-_]+|[-_]+$/g, "")
}

/** A source name from a folder name: the same steps with `_` turned into `-` and a 32-character cut. */
export function slugifySource(folder: string): string {
  return folder
    .normalize("NFKC")
    .toLowerCase()
    .replace(/[^a-z0-9-]/g, "-")
    .replace(/-+/g, "-")
    .slice(0, MAX_SOURCE_LENGTH)
    .replace(/^-+|-+$/g, "")
}

/**
 * The initial source for a dropped top folder: its slug, or "" (the user picks one) when the
 * slug breaks the source rule or is reserved (built-in, route word or Local external source).
 */
export function sourceFromFolder(folder: string, rules: RulesPayload): string {
  const slug = slugifySource(folder)
  if (!slug || !new RegExp(rules.sourceNamePattern).test(slug)) return ""
  if (rules.reservedSources.includes(slug)) return ""
  return slug
}

/** Tags trimmed, cut to `maxTagLength`, deduplicated case-insensitively (first spelling kept), first `maxTags` kept. */
export function defaultTags(tags: unknown[], rules: RulesPayload): string[] {
  const out: string[] = []
  const seen = new Set<string>()
  for (const tag of tags) {
    if (typeof tag !== "string") continue
    const cut = tag.replace(CONTROL, "").trim().slice(0, rules.maxTagLength).trim()
    const key = cut.toLowerCase()
    if (!cut || seen.has(key)) continue
    seen.add(key)
    out.push(cut)
    if (out.length >= rules.maxTags) break
  }
  return out
}

/** A description cut to `maxDescriptionLength`, control characters except newlines removed. */
export function defaultDescription(value: unknown, rules: RulesPayload): string {
  if (typeof value !== "string") return ""
  // eslint-disable-next-line no-control-regex
  return value.replace(/[\u0000-\u0009\u000b-\u001f\u007f-\u009f]/g, "").trim().slice(0, rules.maxDescriptionLength).trim()
}

/** `name` with the first free `-2`, `-3`, ... suffix against `taken`, kept within 64 characters. */
export function uniqueName(name: string, taken: ReadonlySet<string>): string {
  if (!taken.has(name)) return name
  for (let n = 2; ; n++) {
    const suffix = `-${n}`
    const base = name.slice(0, MAX_NAME_LENGTH - suffix.length).replace(/[-_]+$/, "")
    const candidate = `${base}${suffix}`
    if (!taken.has(candidate)) return candidate
  }
}

/** One item of an sdpm manifest.json, keyed by its `file` (relative to the top folder). */
export interface ManifestItem {
  name?: string
  tags: string[]
  description?: string
}

export interface ParsedManifest {
  source?: string
  byFile: Map<string, ManifestItem>
}

/** Read an sdpm manifest (list form, `{"icons": [...]}` or `{"assets": [...]}`); null when it is not one. */
export function parseManifest(data: unknown): ParsedManifest | null {
  let items: unknown
  let source: string | undefined
  if (Array.isArray(data)) {
    items = data
  } else if (data && typeof data === "object") {
    const record = data as Record<string, unknown>
    items = Array.isArray(record.icons) ? record.icons : record.assets
    if (typeof record.source === "string" && record.source.trim()) source = record.source.trim()
  }
  if (!Array.isArray(items)) return null
  const byFile = new Map<string, ManifestItem>()
  for (const item of items) {
    if (!item || typeof item !== "object") continue
    const { name, file, tags, description } = item as Record<string, unknown>
    if (typeof file !== "string" || !file) continue
    byFile.set(file.replace(/\\/g, "/").replace(/^\.\//, ""), {
      name: typeof name === "string" ? name : undefined,
      tags: Array.isArray(tags) ? tags.filter((t): t is string => typeof t === "string") : [],
      description: typeof description === "string" ? description : undefined,
    })
  }
  return { source, byFile }
}

/** A tray row before the user edits it. */
export interface DraftRow {
  file: Blob
  /** The original file name (shown in the tray). */
  fileName: string
  /** Lowercased extension (`.svg`, `.png`, `.jpg`, `.jpeg`). */
  ext: string
  name: string
  source: string
  tags: string[]
  description: string
  /** Set to the original stem when a manifest entry's stem is not a valid name: `assets:<source>/<stem>` stops resolving. */
  staleRef?: string
}

export interface DraftContext {
  rules: RulesPayload
  /** Source for single files and pastes: the user's last used source. */
  lastSource?: string
  /** Counter for `asset-<n>` names; shared across calls so the numbers keep increasing. */
  counter?: { next: number }
}

function stemOf(fileName: string): string {
  const dot = fileName.lastIndexOf(".")
  return dot > 0 ? fileName.slice(0, dot) : fileName
}

/**
 * Initial rows for collected files. `manifests` maps a top folder name to its parsed
 * manifest.json. Names are not yet made unique; call `assignUniqueNames` with the existing names.
 */
export function draftRows(
  files: CollectedFile[],
  manifests: ReadonlyMap<string, ParsedManifest>,
  ctx: DraftContext,
): DraftRow[] {
  const { rules } = ctx
  const counter = ctx.counter ?? { next: 1 }
  return files.map((collected) => {
    const stem = stemOf(collected.fileName)
    const manifest = collected.top !== null ? manifests.get(collected.top) : undefined
    const relative = [...collected.folders, collected.fileName].join("/")
    const entry = manifest?.byFile.get(relative)
    const tags: string[] = []
    let name = slugifyName(stem)
    if (!name) {
      name = `asset-${counter.next++}`
      tags.push(stem)
    }
    if (entry?.name && entry.name !== name) tags.push(entry.name)
    tags.push(...collected.folders, ...(entry?.tags ?? []))
    let source: string
    if (collected.top === null) {
      source = ctx.lastSource || FALLBACK_SOURCE
    } else {
      source = sourceFromFolder(manifest?.source ?? collected.top, rules)
    }
    return {
      file: collected.file,
      fileName: collected.fileName,
      ext: collected.ext,
      name,
      source,
      tags: defaultTags(tags, rules),
      description: defaultDescription(entry?.description, rules),
      ...(entry && name !== stem ? { staleRef: stem } : {}),
    }
  })
}

/**
 * Give every row a name that is free in its source: against earlier rows of the same source
 * and `existing[source]` (`GET /assets/names`). Rows are changed in place and returned.
 */
export function assignUniqueNames<T extends { name: string; source: string }>(
  rows: T[],
  existing: Readonly<Record<string, readonly string[]>>,
): T[] {
  const taken = new Map<string, Set<string>>()
  for (const row of rows) {
    let names = taken.get(row.source)
    if (!names) {
      names = new Set(existing[row.source] ?? [])
      taken.set(row.source, names)
    }
    row.name = uniqueName(row.name, names)
    names.add(row.name)
  }
  return rows
}
