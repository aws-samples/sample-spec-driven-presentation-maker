// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * Collect the files of one import (design §8.3 "ファイルの集め方"): a drop (files, folders and
 * ZIPs mixed), an `<input>` (with `webkitdirectory` for folders) or a paste. Each file keeps
 * its top folder (the dropped folder or the ZIP) and the sub folders below it, which become
 * the initial source and tags. Files outside the accepted types and sizes are listed as
 * skipped with a reason and never sent; the server makes the final check.
 * Limits come from the `rules` of `GET /assets/sources`.
 */
import { unzip, type UnzipFileInfo, type Unzipped } from "fflate"

import type { RulesPayload } from "@/services/assetService"
import { parseManifest, type ParsedManifest } from "@/lib/assets/defaults"

export type SkipReason = "unsupported_type" | "too_large"

export interface CollectedFile {
  file: Blob
  fileName: string
  /** Lowercased extension (one of `rules.extensions`). */
  ext: string
  /** The dropped folder or ZIP the file came from; null for a single file or a paste. */
  top: string | null
  /** Folders between the top folder and the file. */
  folders: string[]
}

export interface SkippedFile {
  /** Path as shown to the user (`folder/file.ext`). */
  path: string
  reason: SkipReason
}

export interface CollectResult {
  files: CollectedFile[]
  /** Parsed manifest.json found directly under a top folder, by top folder name. */
  manifests: Map<string, ParsedManifest>
  skipped: SkippedFile[]
  /** Accepted files left out because the import already holds `rules.maxFilesPerImport`. */
  overflow: number
}

/** A file with its path segments: the top folder first when there is one, the file name last. */
export interface RawFile {
  file: Blob
  path: string[]
}

const MANIFEST = "manifest.json"

function extOf(name: string): string {
  const dot = name.lastIndexOf(".")
  return dot > 0 ? name.slice(dot).toLowerCase() : ""
}

function stemOf(name: string): string {
  const dot = name.lastIndexOf(".")
  return dot > 0 ? name.slice(0, dot) : name
}

/** Dot files and folders (`.DS_Store`, `.git/`) and macOS resource forks are dropped silently. */
function ignored(path: string[]): boolean {
  return path[0] === "__MACOSX" || path.some((segment) => segment.startsWith("."))
}

function unzipAsync(data: Uint8Array, filter: (info: UnzipFileInfo) => boolean): Promise<Unzipped> {
  return new Promise((resolve, reject) => {
    unzip(data, { filter }, (error, files) => (error ? reject(error) : resolve(files)))
  })
}

/**
 * Expand one ZIP into raw files under its folder name: the single top folder inside it, or the
 * ZIP's stem. Nested ZIPs are not expanded; files whose declared size is over the limit are not
 * extracted.
 */
async function expandZip(zip: Blob, zipName: string, rules: RulesPayload, skipped: SkippedFile[]): Promise<RawFile[]> {
  const allowed = new Set(rules.extensions)
  const filter = (info: UnzipFileInfo): boolean => {
    if (info.name.endsWith("/")) return false
    const path = info.name.split("/").filter(Boolean)
    if (ignored(path)) return false
    const shown = `${zipName}/${info.name}`
    const name = path[path.length - 1]
    if (info.compression !== 0 && info.compression !== 8) {
      skipped.push({ path: shown, reason: "unsupported_type" })
      return false
    }
    if (name === MANIFEST) return info.originalSize <= rules.maxAssetBytes
    if (!allowed.has(extOf(name))) {
      skipped.push({ path: shown, reason: "unsupported_type" })
      return false
    }
    if (info.originalSize > rules.maxAssetBytes) {
      skipped.push({ path: shown, reason: "too_large" })
      return false
    }
    return true
  }
  let files: Unzipped
  try {
    files = await unzipAsync(new Uint8Array(await zip.arrayBuffer()), filter)
  } catch {
    skipped.push({ path: zipName, reason: "unsupported_type" })
    return []
  }
  const entries = Object.entries(files).map(([name, data]) => ({ path: name.split("/").filter(Boolean), data }))
  const firsts = new Set(entries.map((e) => e.path[0]))
  const singleTop = entries.length > 0 && firsts.size === 1 && entries.every((e) => e.path.length > 1)
  const top = stemOf(zipName)
  return entries.map(({ path, data }) => ({
    file: new Blob([data as BlobPart]),
    path: singleTop ? path : [top, ...path],
  }))
}

/**
 * Sort raw files into accepted files, manifests and skipped files. ZIPs are expanded in place.
 * `already` is how many files the import holds, so the total stays within `rules.maxFilesPerImport`.
 */
export async function collectFiles(
  raws: RawFile[],
  rules: RulesPayload,
  { already = 0, onZipExpanded }: {
    already?: number
    /** Called with the number of entries each expanded ZIP holds. */
    onZipExpanded?: (entries: number) => void
  } = {},
): Promise<CollectResult> {
  const result: CollectResult = { files: [], manifests: new Map(), skipped: [], overflow: 0 }
  const allowed = new Set(rules.extensions)
  const queue: { raw: RawFile; fromZip: boolean }[] = raws.map((raw) => ({ raw, fromZip: false }))
  for (let i = 0; i < queue.length; i++) {
    const { raw, fromZip } = queue[i]
    const path = raw.path.filter(Boolean)
    if (path.length === 0 || ignored(path)) continue
    const fileName = path[path.length - 1]
    const shown = path.join("/")
    const ext = extOf(fileName)
    if (ext === ".zip") {
      if (fromZip) {
        result.skipped.push({ path: shown, reason: "unsupported_type" })
        continue
      }
      const expanded = await expandZip(raw.file, fileName, rules, result.skipped)
      onZipExpanded?.(expanded.length)
      queue.splice(i + 1, 0, ...expanded.map((r) => ({ raw: r, fromZip: true })))
      continue
    }
    if (fileName === MANIFEST && path.length === 2) {
      if (raw.file.size <= rules.maxAssetBytes) {
        try {
          const parsed = parseManifest(JSON.parse(await raw.file.text()))
          if (parsed) result.manifests.set(path[0], parsed)
        } catch { /* not JSON: ignored like any other non-asset file */ }
      }
      continue
    }
    if (!allowed.has(ext)) {
      result.skipped.push({ path: shown, reason: "unsupported_type" })
      continue
    }
    if (raw.file.size === 0 || raw.file.size > rules.maxAssetBytes) {
      result.skipped.push({ path: shown, reason: "too_large" })
      continue
    }
    if (already + result.files.length >= rules.maxFilesPerImport) {
      result.overflow++
      continue
    }
    result.files.push({
      file: raw.file,
      fileName,
      ext,
      top: path.length > 1 ? path[0] : null,
      folders: path.slice(1, -1),
    })
  }
  return result
}

function readAllEntries(reader: FileSystemDirectoryReader): Promise<FileSystemEntry[]> {
  return new Promise((resolve, reject) => {
    const all: FileSystemEntry[] = []
    const next = () => reader.readEntries((batch) => {
      if (batch.length === 0) return resolve(all)
      all.push(...batch)
      next()
    }, reject)
    next()
  })
}

async function walk(entry: FileSystemEntry, parents: string[], out: RawFile[]): Promise<void> {
  if (entry.isFile) {
    const file = await new Promise<File>((resolve, reject) => (entry as FileSystemFileEntry).file(resolve, reject))
    out.push({ file, path: [...parents, entry.name] })
  } else if (entry.isDirectory) {
    const children = await readAllEntries((entry as FileSystemDirectoryEntry).createReader())
    for (const child of children) await walk(child, [...parents, entry.name], out)
  }
}

/** Raw files of a drop or a paste: folders are walked (`webkitGetAsEntry`), loose files kept as they are. */
export async function rawFilesFromDataTransfer(dt: DataTransfer): Promise<RawFile[]> {
  // Entries must be taken synchronously: the items are emptied once the event handler returns.
  const entries: FileSystemEntry[] = []
  const loose: File[] = []
  for (const item of Array.from(dt.items ?? [])) {
    if (item.kind !== "file") continue
    const entry = typeof item.webkitGetAsEntry === "function" ? item.webkitGetAsEntry() : null
    if (entry) {
      entries.push(entry)
    } else {
      const file = item.getAsFile()
      if (file) loose.push(file)
    }
  }
  if (entries.length === 0 && loose.length === 0) loose.push(...Array.from(dt.files ?? []))
  const out: RawFile[] = loose.map((file) => ({ file, path: [file.name] }))
  for (const entry of entries) await walk(entry, [], out)
  return out
}

/** Raw files of an `<input type="file">`; with `webkitdirectory` the relative path names the folders. */
export function rawFilesFromInput(files: ArrayLike<File>): RawFile[] {
  return Array.from(files).map((file) => ({
    file,
    path: (file.webkitRelativePath || file.name).split("/").filter(Boolean),
  }))
}
