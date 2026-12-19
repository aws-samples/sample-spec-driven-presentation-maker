// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * Initial values of the import dialog's files, without AI: the file name kept as the display
 * name, an sdpm manifest.json's aliases (v1: name), key, tags, description, kind and background, and the
 * new source a dropped folder proposes. Limits come from the `rules` of `GET /assets/sources`.
 */
import type { RulesPayload } from "@/services/assetService"
import type { CollectedFile } from "@/lib/assets/collectFiles"

/** Longest asset name (`ASSET_NAME_RE`: 1-64 characters). */
export const MAX_NAME_LENGTH = 64
/** Source of single files and pastes when the user has none yet. */
export const FALLBACK_SOURCE = "my-assets"

// eslint-disable-next-line no-control-regex
const CONTROL = /[\u0000-\u001f\u007f-\u009f]/g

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

/**
 * The aliases saved after the name field: control characters removed, trimmed, empty ones and
 * those longer than `maxAliasLength` dropped (not cut: a cut alias is another name), deduplicated
 * case-insensitively together with the name field, at most `maxAliases` counting the name field.
 */
export function defaultAliases(values: unknown[], nameField: string, rules: RulesPayload): string[] {
  const maxLength = rules.maxAliasLength ?? 200
  const max = (rules.maxAliases ?? 50) - 1
  const out: string[] = []
  const seen = new Set<string>([nameField.toLowerCase()])
  for (const value of values) {
    if (out.length >= max) break
    if (typeof value !== "string") continue
    const alias = value.replace(CONTROL, "").trim()
    const key = alias.toLowerCase()
    if (!alias || alias.length > maxLength || seen.has(key)) continue
    seen.add(key)
    out.push(alias)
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
  /** v2: the reference key (the `assets` object's key). */
  key?: string
  /** The name field's initial value: v2 the first alias, v1 the `name`. */
  name?: string
  /** v2: the aliases after the first one. */
  extraAliases?: string[]
  tags: string[]
  description?: string
  /** v2: the asset kind (the item's, else the manifest's default). */
  kind?: string
  /** v2: the intended background. */
  background?: string
}

export interface ParsedManifest {
  source?: string
  byFile: Map<string, ManifestItem>
}

const V2_FORMAT = "sdpm-assets/2"

const str = (value: unknown): string | undefined => (typeof value === "string" ? value : undefined)
const strings = (value: unknown): string[] => (Array.isArray(value) ? value.filter((t): t is string => typeof t === "string") : [])
const relativeFile = (file: string): string => file.replace(/\\/g, "/").replace(/^\.\//, "")

/**
 * Read an sdpm manifest: v2 (`{"format": "sdpm-assets/2", "assets": {<key>: {...}}}`) or v1
 * (list form, `{"icons": [...]}` or `{"assets": [...]}`); null when it is not one. An object
 * `assets` without the v2 `format` is not a manifest (the engine's rule).
 */
export function parseManifest(data: unknown): ParsedManifest | null {
  let items: unknown
  let source: string | undefined
  if (Array.isArray(data)) {
    items = data
  } else if (data && typeof data === "object") {
    const record = data as Record<string, unknown>
    if (typeof record.source === "string" && record.source.trim()) source = record.source.trim()
    const assets = record.assets
    if (assets && typeof assets === "object" && !Array.isArray(assets)) {
      if (record.format !== V2_FORMAT) return null
      const defaultKind = str(record.kind)
      const byFile = new Map<string, ManifestItem>()
      for (const [key, item] of Object.entries(assets as Record<string, unknown>)) {
        if (!item || typeof item !== "object") continue
        const { aliases, file, tags, description, kind, background } = item as Record<string, unknown>
        if (typeof file !== "string" || !file) continue
        const [first, ...rest] = strings(aliases)
        byFile.set(relativeFile(file), {
          key,
          name: first,
          extraAliases: rest,
          tags: strings(tags),
          description: str(description),
          kind: str(kind) ?? defaultKind,
          background: str(background),
        })
      }
      return { source, byFile }
    }
    items = Array.isArray(record.icons) ? record.icons : assets
  }
  if (!Array.isArray(items)) return null
  const byFile = new Map<string, ManifestItem>()
  for (const item of items) {
    if (!item || typeof item !== "object") continue
    const { name, file, tags, description } = item as Record<string, unknown>
    if (typeof file !== "string" || !file) continue
    byFile.set(relativeFile(file), {
      name: str(name),
      tags: strings(tags),
      description: str(description),
    })
  }
  return { source, byFile }
}

function stemOf(fileName: string): string {
  const dot = fileName.lastIndexOf(".")
  return dot > 0 ? fileName.slice(0, dot) : fileName
}

/** A file of the import dialog before the user edits it. */
export interface ImportDraft {
  file: Blob
  /** The original file name. */
  fileName: string
  /** Lowercased extension (`.svg`, `.png`, `.jpg`, `.jpeg`). */
  ext: string
  /** The file name without its extension. */
  stem: string
  /** The name field: the manifest's first alias (v1: `name`), else the stem, cut to `maxAliasLength`. */
  displayName: string
  /** The manifest's other aliases (v2), within the alias rules; not shown. */
  extraAliases: string[]
  /** The reference key of the file's sdpm manifest entry (v2 key, v1 stem). */
  fixedKey?: string
  top: string | null
  folders: string[]
  /** Tags from the file's sdpm manifest entry (folder names are added on screen, not here). */
  ownTags: string[]
  description: string
  kind: string
  background: string
}

/** Initial values of the dialog's files; `manifests` maps a top folder to its parsed manifest.json. */
export function draftImportRows(
  files: CollectedFile[],
  manifests: ReadonlyMap<string, ParsedManifest>,
  rules: RulesPayload,
): ImportDraft[] {
  const maxName = rules.maxAliasLength ?? 200
  return files.map((collected) => {
    const stem = stemOf(collected.fileName)
    const manifest = collected.top !== null ? manifests.get(collected.top) : undefined
    const entry = manifest?.byFile.get([...collected.folders, collected.fileName].join("/"))
    const named = (entry?.name ?? "").replace(CONTROL, "").trim()
    const displayName = (named || stem).slice(0, maxName).trim() || stem
    return {
      file: collected.file,
      fileName: collected.fileName,
      ext: collected.ext,
      stem,
      displayName,
      extraAliases: defaultAliases(entry?.extraAliases ?? [], displayName, rules),
      ...(entry ? { fixedKey: entry.key ?? stem } : {}),
      top: collected.top,
      folders: collected.folders,
      ownTags: defaultTags(entry?.tags ?? [], rules),
      description: defaultDescription(entry?.description, rules),
      kind: entry?.kind && rules.kinds.includes(entry.kind) ? entry.kind : "",
      background: entry?.background && rules.backgrounds.includes(entry.background) ? entry.background : "",
    }
  })
}

/**
 * The new source a dropped folder proposes: the manifest's `source`, else the folder name,
 * only as it is (no slugifying) and only when it follows the source rule, is not reserved and
 * is not an existing source; "" otherwise.
 */
export function proposeSource(
  top: string,
  manifestSource: string | undefined,
  rules: RulesPayload,
  existingSources: readonly string[],
): string {
  const name = manifestSource ?? top
  if (!new RegExp(rules.sourceNamePattern).test(name)) return ""
  if (rules.reservedSources.includes(name) || existingSources.includes(name)) return ""
  return name
}
