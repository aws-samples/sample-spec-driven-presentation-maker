// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
"use client"

/**
 * The import dialog's session, owned by the Assets page: reading files (in chunks of 20, the
 * rows appear as they are read), the one destination, the folder-name tags, the reference
 * keys (a preview until saving), the tag suggestions of the destination, saving through
 * `saveRows` and the one-line result afterwards.
 */

import { useCallback, useEffect, useMemo, useRef, useState } from "react"
import { useTranslations } from "next-intl"
import { IS_LOCAL } from "@/lib/mode"
import { collectFiles, type RawFile, type SkippedFile } from "@/lib/assets/collectFiles"
import { draftImportRows, proposeSource, type ParsedManifest } from "@/lib/assets/defaults"
import { defaultApi, newUploadId, saveRows, type QueueRow } from "@/lib/assets/importQueue"
import { RETRYABLE_CODES } from "@/lib/assets/rejectReason"
import { assignKeys } from "@/lib/assets/keys"
import { sha256Hex } from "@/lib/assets/contentHash"
import { mergeTagCounts, normTag, type PoolTag, type WordValue } from "@/lib/assets/tagMatch"
import { assetNames, assetTags, type RulesPayload, type TagCount } from "@/services/assetService"
import { effectiveTags, type ImportRow } from "@/components/assets/importRow"

/** Files read per step: the rows of a step appear together. */
export const LOAD_CHUNK = 20

export interface ImportResult {
  destination: string
  added: ImportRow[]
  failed: ImportRow[]
  /** Saved rows whose SVG looks different after the clean-up. */
  changed: ImportRow[]
}

export interface UseAssetImport {
  open: boolean
  rows: ImportRow[]
  skipped: SkippedFile[]
  overflow: number
  loading: { done: number; total: number } | null
  saveQueued: boolean
  saving: { done: number; total: number } | null
  destination: string
  /** The destination is not one of the user's sources yet (created when saving). */
  destinationIsNew: boolean
  /** A source named in this dialog (listed in the picker until the dialog closes). */
  newSource: string | null
  folderOff: ReadonlySet<string>
  /** `id -> reference key` for the destination (fixed when saving). */
  keys: Map<string, string>
  /** The destination's keys (empty for a new source or while unknown). */
  destinationKeys: string[]
  tagPool: Map<string, PoolTag>
  kindWords: WordValue[]
  bgWords: WordValue[]
  /** The normalised kind words (sub folders with these names are not tags). */
  kindWordSet: ReadonlySet<string>
  result: ImportResult | null
  openEmpty: (destination: string) => void
  addFiles: (raws: RawFile[], destination?: string) => void
  setDestination: (name: string) => void
  updateRow: (id: string, change: Partial<ImportRow>) => void
  updateRows: (ids: readonly string[], change: (row: ImportRow) => Partial<ImportRow>) => void
  removeRows: (ids: readonly string[]) => void
  removeFolderTag: (top: string) => void
  noteTag: (tag: string) => void
  save: () => void
  retryFailed: () => void
  cancel: () => void
  dismissResult: () => void
}

const MANIFEST = "manifest.json"

/** A top-level manifest.json first (its values apply to the files read after it), then by path. */
export function sortRaws(raws: readonly RawFile[]): RawFile[] {
  const collator = new Intl.Collator(undefined, { numeric: true })
  const isManifest = (raw: RawFile) => raw.path.length === 2 && raw.path[1] === MANIFEST
  return [...raws].sort((a, b) =>
    Number(isManifest(b)) - Number(isManifest(a)) || collator.compare(a.path.join("/"), b.path.join("/")))
}

function objectUrl(blob: Blob): string | null {
  return typeof URL.createObjectURL === "function" ? URL.createObjectURL(blob) : null
}

function revoke(rows: readonly ImportRow[]) {
  if (typeof URL.revokeObjectURL !== "function") return
  for (const row of rows) if (row.previewUrl) URL.revokeObjectURL(row.previewUrl)
}

export function useAssetImport({ rules, idToken, ownSources, onSaved }: {
  rules: RulesPayload | null
  idToken: string | undefined
  /** The user's own sources (the destinations that exist). */
  ownSources: readonly string[]
  onSaved: (destination: string) => void
}): UseAssetImport {
  const tMeta = useTranslations("assetMeta")

  const [open, setOpen] = useState(false)
  const [rows, setRowsState] = useState<ImportRow[]>([])
  const [skipped, setSkipped] = useState<SkippedFile[]>([])
  const [overflow, setOverflow] = useState(0)
  const [loading, setLoadingState] = useState<{ done: number; total: number } | null>(null)
  const [saveQueued, setSaveQueued] = useState(false)
  const [saving, setSaving] = useState<{ done: number; total: number } | null>(null)
  const [destination, setDestinationState] = useState("")
  const [newSource, setNewSource] = useState<string | null>(null)
  const [folderOff, setFolderOff] = useState<ReadonlySet<string>>(new Set())
  const [keysBySource, setKeysBySource] = useState<Record<string, string[]>>({})
  const [tagsBySource, setTagsBySource] = useState<Record<string, TagCount[]>>({})
  const [recent, setRecent] = useState<Map<string, number>>(new Map())
  const [result, setResult] = useState<ImportResult | null>(null)

  const rowsRef = useRef<ImportRow[]>([])
  const openRef = useRef(false)
  const loadingRef = useRef<{ done: number; total: number } | null>(null)
  const session = useRef(0)
  const queue = useRef<Promise<void>>(Promise.resolve())
  const manifests = useRef(new Map<string, ParsedManifest>())
  const seqRef = useRef(0)
  const destRef = useRef("")
  const destTouched = useRef(false)
  const saveQueuedRef = useRef(false)
  const savingRef = useRef(false)
  const fetched = useRef(new Map<string, Promise<string[]>>())
  const latest = useRef({ rules, idToken, ownSources, onSaved, folderOff })
  useEffect(() => { latest.current = { rules, idToken, ownSources, onSaved, folderOff } })

  const setRows = useCallback((change: (prev: ImportRow[]) => ImportRow[]) => {
    rowsRef.current = change(rowsRef.current)
    setRowsState(rowsRef.current)
  }, [])
  const setLoading = useCallback((change: (prev: { done: number; total: number } | null) => { done: number; total: number } | null) => {
    loadingRef.current = change(loadingRef.current)
    setLoadingState(loadingRef.current)
  }, [])

  const kindWords = useMemo<WordValue[]>(
    () => (rules?.kinds ?? []).map((value) => ({ value, words: [value, tMeta.has(`kinds.${value}`) ? tMeta(`kinds.${value}`) : value] })),
    [rules, tMeta],
  )
  const bgWords = useMemo<WordValue[]>(
    () => (["dark", "light"] as const).map((value) => ({ value, words: [value, tMeta(`backgrounds.${value}`)] })),
    [tMeta],
  )
  const kindWordSet = useMemo(() => new Set(kindWords.flatMap((k) => k.words.map(normTag))), [kindWords])

  /** The keys of an existing own source, fetched once per dialog ([] when it fails). */
  const keysOf = useCallback((source: string): Promise<string[]> => {
    const { idToken: token, ownSources: own } = latest.current
    if (!own.includes(source) || !token) return Promise.resolve([])
    let pending = fetched.current.get(source)
    if (!pending) {
      const mine = session.current
      pending = assetNames(token, source).catch(() => [] as string[])
      fetched.current.set(source, pending)
      pending.then((keys) => { if (mine === session.current) setKeysBySource((prev) => ({ ...prev, [source]: keys })) })
      assetTags(token, source)
        .catch(() => [] as TagCount[])
        .then((tags) => { if (mine === session.current) setTagsBySource((prev) => ({ ...prev, [source]: tags })) })
    }
    return pending
  }, [])

  const setDest = useCallback((name: string) => {
    destRef.current = name
    setDestinationState(name)
    keysOf(name)
  }, [keysOf])

  /** Forget everything of the last session (object URLs included). */
  const reset = useCallback((dest: string) => {
    session.current++
    queue.current = Promise.resolve()
    revoke(rowsRef.current)
    setRows(() => [])
    setSkipped([])
    setOverflow(0)
    setLoading(() => null)
    saveQueuedRef.current = false
    setSaveQueued(false)
    setSaving(null)
    setNewSource(null)
    setFolderOff(new Set())
    setKeysBySource({})
    setTagsBySource({})
    setRecent(new Map())
    setResult(null)
    manifests.current = new Map()
    fetched.current = new Map()
    seqRef.current = 0
    destTouched.current = false
    setDest(dest)
  }, [setRows, setLoading, setDest])

  const openEmpty = useCallback((dest: string) => {
    reset(dest)
    openRef.current = true
    setOpen(true)
  }, [reset])

  /** Save every row not saved yet into the destination; the keys are fixed here. */
  const doSave = useCallback(async () => {
    const { rules: r, idToken: token, folderOff: off } = latest.current
    if (!r || savingRef.current) return
    savingRef.current = true
    const mine = session.current
    const dest = destRef.current
    // The dialog locks (Cancel, destination, edits) from here, before the keys are fetched.
    setSaving({ done: 0, total: rowsRef.current.filter((row) => row.state !== "available").length })
    let finishedSave = false
    try {
      const existing = await keysOf(dest)
      if (mine !== session.current) return
      const todo = rowsRef.current.filter((row) => row.state !== "available")
      const keys = assignKeys(todo, existing, r.assetNamePattern)
      const queued: QueueRow[] = todo.map((row) => ({
        id: row.id,
        file: row.file,
        ext: row.ext,
        name: keys.get(row.id)!,
        displayName: row.displayName,
        extraAliases: row.extraAliases,
        source: dest,
        tags: effectiveTags(row, off, kindWordSet, r),
        description: row.description,
        kind: row.kind,
        background: row.background,
        state: "queued",
        ...(row.uploadId ? { uploadId: row.uploadId } : {}),
        ...(row.staged ? { staged: row.staged } : {}),
      }))
      const finished = new Set<string>()
      setSaving({ done: 0, total: queued.length })
      const mode = IS_LOCAL ? "local" : "cloud"
      await saveRows(queued, {
        mode,
        api: defaultApi(mode, token ?? ""),
        onUpdate: (q) => {
          if (mine !== session.current) return
          setRows((prev) => prev.map((row) => (row.id === q.id
            ? { ...row, state: q.state, code: q.code, asset: q.asset, uploadId: q.uploadId, staged: q.staged }
            : row)))
          if ((q.state === "available" || q.state === "rejected") && !finished.has(q.id)) {
            finished.add(q.id)
            setSaving((prev) => prev && { ...prev, done: finished.size })
          }
        },
      })
      finishedSave = true
    } finally {
      savingRef.current = false
      if (!finishedSave && mine === session.current) setSaving(null)
    }
    if (mine !== session.current) return
    const saved = rowsRef.current
    setResult({
      destination: dest,
      added: saved.filter((row) => row.state === "available"),
      failed: saved.filter((row) => row.state === "rejected"),
      changed: saved.filter((row) => row.state === "available" && row.asset?.sanitized?.visual),
    })
    setSaving(null)
    openRef.current = false
    setOpen(false)
    latest.current.onSaved(dest)
  }, [keysOf, kindWordSet, setRows])

  const readFiles = useCallback(async (raws: RawFile[], mine: number, progress: { counted: number }) => {
    const r = latest.current.rules
    if (!r) return
    const sorted = sortRaws(raws)
    const hadRows = rowsRef.current.length > 0
    let proposed = false
    for (let start = 0; start < sorted.length; start += LOAD_CHUNK) {
      const chunk = sorted.slice(start, start + LOAD_CHUNK)
      let expanded = 0
      const collected = await collectFiles(chunk, r, {
        already: rowsRef.current.length,
        onZipExpanded: (entries) => {
          expanded += entries - 1
          setLoading((prev) => prev && { ...prev, total: prev.total + entries - 1 })
        },
      })
      if (mine !== session.current) return
      for (const [top, manifest] of collected.manifests) manifests.current.set(top, manifest)
      const drafts = draftImportRows(collected.files, manifests.current, r)
      const hashes = await Promise.all(drafts.map((d) => sha256Hex(d.file).catch(() => "")))
      if (mine !== session.current) return
      if (!proposed && !hadRows && !destTouched.current) {
        const top = drafts.find((d) => d.top !== null)?.top
        if (top) {
          proposed = true
          const name = proposeSource(top, manifests.current.get(top)?.source, r, latest.current.ownSources)
          if (name) {
            setNewSource(name)
            setDest(name)
          }
        }
      }
      const added: ImportRow[] = drafts.map((d, i) => ({
        id: newUploadId(),
        file: d.file,
        fileName: d.fileName,
        ext: d.ext,
        previewUrl: objectUrl(d.file),
        stem: d.stem,
        seq: ++seqRef.current,
        displayName: d.displayName,
        extraAliases: d.extraAliases,
        ...(d.fixedKey ? { fixedKey: d.fixedKey } : {}),
        top: d.top,
        folders: d.folders,
        ownTags: d.ownTags,
        droppedAuto: [],
        description: d.description,
        kind: d.kind,
        background: d.background,
        hash: hashes[i],
        state: "queued",
        ...(IS_LOCAL ? { uploadId: newUploadId() } : {}),
      }))
      setRows((prev) => [...prev, ...added])
      if (collected.skipped.length) setSkipped((prev) => [...prev, ...collected.skipped])
      if (collected.overflow) setOverflow((prev) => prev + collected.overflow)
      progress.counted += chunk.length
      setLoading((prev) => prev && { ...prev, done: prev.done + chunk.length + expanded })
    }
  }, [setDest, setLoading, setRows])

  const addFiles = useCallback((raws: RawFile[], dest?: string) => {
    if (!latest.current.rules || savingRef.current || raws.length === 0) return
    if (!openRef.current) {
      reset(dest ?? destRef.current)
      openRef.current = true
      setOpen(true)
    }
    const mine = session.current
    setLoading((prev) => ({ done: prev?.done ?? 0, total: (prev?.total ?? 0) + raws.length }))
    queue.current = queue.current.then(async () => {
      const progress = { counted: 0 }
      try {
        await readFiles(raws, mine, progress)
      } catch {
        // What could not be read is left out; the rest of the import stays.
        if (mine === session.current) {
          setLoading((prev) => prev && { ...prev, done: prev.done + raws.length - progress.counted })
        }
      }
      if (mine !== session.current) return
      // The queue is empty when this job was the last one added.
      if (loadingRef.current && loadingRef.current.done >= loadingRef.current.total) {
        setLoading(() => null)
        if (saveQueuedRef.current) {
          saveQueuedRef.current = false
          setSaveQueued(false)
          doSave()
        }
      }
    })
  }, [reset, readFiles, setLoading, doSave])

  const save = useCallback(() => {
    if (savingRef.current) return
    if (loadingRef.current) {
      saveQueuedRef.current = true
      setSaveQueued(true)
      return
    }
    doSave()
  }, [doSave])

  const setDestination = useCallback((name: string) => {
    destTouched.current = true
    if (!latest.current.ownSources.includes(name)) setNewSource(name)
    setDest(name)
  }, [setDest])

  const updateRow = useCallback((id: string, change: Partial<ImportRow>) => {
    setRows((prev) => prev.map((row) => (row.id === id ? { ...row, ...change, edited: true } : row)))
  }, [setRows])

  const updateRows = useCallback((ids: readonly string[], change: (row: ImportRow) => Partial<ImportRow>) => {
    const set = new Set(ids)
    setRows((prev) => prev.map((row) => (set.has(row.id) ? { ...row, ...change(row), edited: true } : row)))
  }, [setRows])

  const removeRows = useCallback((ids: readonly string[]) => {
    const set = new Set(ids)
    revoke(rowsRef.current.filter((row) => set.has(row.id)))
    setRows((prev) => prev.filter((row) => !set.has(row.id)))
  }, [setRows])

  const removeFolderTag = useCallback((top: string) => {
    setFolderOff((prev) => new Set([...prev, top]))
  }, [])

  const noteTag = useCallback((tag: string) => {
    setRecent((prev) => new Map(prev).set(normTag(tag), prev.size + 1))
  }, [])

  const cancel = useCallback(() => {
    // A running save cannot be taken back; it ends with its own result line.
    if (savingRef.current) return
    reset(destRef.current)
    openRef.current = false
    setOpen(false)
  }, [reset])

  const dismissResult = useCallback(() => {
    revoke(rowsRef.current)
    setRows(() => [])
    setResult(null)
  }, [setRows])

  const retryFailed = useCallback(() => {
    if (!result) return
    const again = new Set(result.failed.filter((row) => RETRYABLE_CODES.has(row.code ?? "")).map((row) => row.id))
    revoke(rowsRef.current.filter((row) => !again.has(row.id)))
    setRows((prev) => prev
      .filter((row) => again.has(row.id))
      .map((row) => ({ ...row, state: "queued", code: undefined, asset: undefined })))
    setResult(null)
    // The keys are made again against the destination as it is now.
    fetched.current.delete(result.destination)
    setKeysBySource((prev) => {
      const next = { ...prev }
      delete next[result.destination]
      return next
    })
    destTouched.current = true
    setDest(result.destination)
    openRef.current = true
    setOpen(true)
  }, [result, setRows, setDest])

  const destinationKeys = useMemo(() => keysBySource[destination] ?? [], [keysBySource, destination])
  const keys = useMemo(
    () => (rules ? assignKeys(rows, destinationKeys, rules.assetNamePattern) : new Map<string, string>()),
    [rows, destinationKeys, rules],
  )
  const tagPool = useMemo(() => {
    const counts = new Map<string, number>()
    for (const row of rows) for (const tag of row.ownTags) counts.set(tag, (counts.get(tag) ?? 0) + 1)
    return mergeTagCounts(tagsBySource[destination] ?? [], counts, recent)
  }, [rows, tagsBySource, destination, recent])

  return {
    open, rows, skipped, overflow, loading, saveQueued, saving, destination,
    destinationIsNew: !ownSources.includes(destination),
    newSource, folderOff, keys, destinationKeys, tagPool, kindWords, bgWords, kindWordSet, result,
    openEmpty, addFiles, setDestination, updateRow, updateRows, removeRows, removeFolderTag, noteTag,
    save, retryFailed, cancel, dismissResult,
  }
}
