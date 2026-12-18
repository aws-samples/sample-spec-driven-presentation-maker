// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * Assets page (design §8.2): what the agent can place on slides. Sources on the left (own,
 * built-in, Local external) with their switches, the selected source's assets as a grid, a
 * detail panel, and a search box that shows what the agent's `search_assets` finds. Files,
 * folders and ZIPs dropped anywhere on the page (or pasted, or picked with "Add assets") go
 * to the import tray first. User SVGs are only ever shown as `<img>`.
 */

"use client"

import { useCallback, useEffect, useRef, useState } from "react"
import { useTranslations } from "next-intl"
import { ChevronDown, Copy, Search, Upload, X } from "lucide-react"
import { useAuth } from "@/hooks/useAuth"
import { AppShell } from "@/components/AppShell"
import { ConfirmDialog } from "@/components/ConfirmDialog"
import { IS_LOCAL } from "@/lib/mode"
import {
  AssetApiError,
  assetNames,
  deleteSource,
  listAssets,
  listSources,
  searchAssets,
  setSourceEnabled,
  type SourceKind,
  type AssetPage,
  type AssetView,
  type SearchMatch,
  type SourceRow,
  type SourcesResponse,
} from "@/services/assetService"
import { collectFiles, rawFilesFromInput, type RawFile, type SkippedFile } from "@/lib/assets/collectFiles"
import { assignUniqueNames, draftRows } from "@/lib/assets/defaults"
import { newUploadId } from "@/lib/assets/importQueue"
import { rejectKey } from "@/lib/assets/rejectReason"
import { SourceList } from "@/components/assets/SourceList"
import { AssetGrid } from "@/components/assets/AssetGrid"
import { AssetDetailPanel } from "@/components/assets/AssetDetailPanel"
import { AssetDropTarget } from "@/components/assets/AssetDropTarget"
import { ImportTray } from "@/components/assets/ImportTray"
import { BackgroundToggle, backgroundProps, type PreviewBackground } from "@/components/assets/BackgroundToggle"
import type { TrayRow } from "@/components/assets/trayRow"

/** Assets shown per "Show more". */
const PAGE = 100
/** Largest page the list routes answer. */
const MAX_PAGE = 200
const SEARCH_DEBOUNCE_MS = 300

type Selection = { kind: SourceKind; source: string }

export default function AssetsPage() {
  const t = useTranslations("assetsPage")
  const tAll = useTranslations()
  const auth = useAuth()
  const idToken = auth.user?.id_token

  const [overview, setOverview] = useState<SourcesResponse | null>(null)
  const [loadFailed, setLoadFailed] = useState(false)
  const [selected, setSelected] = useState<Selection | null>(null)
  const [list, setList] = useState<AssetPage | null>(null)
  const [listLoading, setListLoading] = useState(false)
  const [loadingMore, setLoadingMore] = useState(false)
  const [detail, setDetail] = useState<AssetView | null>(null)
  const [bg, setBg] = useState<PreviewBackground>("light")
  const [query, setQuery] = useState("")
  const [search, setSearch] = useState<{ query: string; matches: SearchMatch[]; warning: boolean } | null>(null)
  const [searching, setSearching] = useState(false)
  const [searchFailed, setSearchFailed] = useState(false)
  const [trayOpen, setTrayOpen] = useState(false)
  const [trayRows, setTrayRows] = useState<TrayRow[]>([])
  const [skipped, setSkipped] = useState<SkippedFile[]>([])
  const [overflow, setOverflow] = useState(0)
  const [existingNames, setExistingNames] = useState<Record<string, string[]>>({})
  const [lastSource, setLastSource] = useState("")
  const [sourceToDelete, setSourceToDelete] = useState<SourceRow | null>(null)
  const [toggling, setToggling] = useState<string | null>(null)
  const [addMenu, setAddMenu] = useState(false)
  const [toast, setToast] = useState<{ message: string; type: "success" | "error" } | null>(null)

  const imageRetried = useRef(false)
  const loadSeq = useRef(0)
  const nameCounter = useRef({ next: 1 })
  const trayRowsRef = useRef(trayRows)
  const existingRef = useRef(existingNames)
  const savedTo = useRef<string | null>(null)
  const fileInput = useRef<HTMLInputElement | null>(null)
  const folderInput = useRef<HTMLInputElement | null>(null)
  useEffect(() => {
    trayRowsRef.current = trayRows
    existingRef.current = existingNames
  })

  const showToast = useCallback((message: string, type: "success" | "error" = "success") => {
    setToast({ message, type })
    setTimeout(() => setToast(null), 3000)
  }, [])
  const errorText = useCallback(
    (error: unknown) => tAll(rejectKey(error instanceof AssetApiError ? error.code : null)),
    [tAll],
  )

  /** Reload the sources; keep `prefer` (or the current selection) when it still exists. */
  const refreshSources = useCallback(async (prefer?: Selection) => {
    if (!idToken) return
    try {
      const data = await listSources(idToken)
      setOverview(data)
      setLoadFailed(false)
      setSelected((prev) => {
        const want = prefer ?? prev
        if (want && data.sources.some((s) => s.kind === want.kind && s.source === want.source)) return want
        const first = data.sources.find((s) => s.kind === "user") ?? data.sources[0]
        return first ? { kind: first.kind, source: first.source } : null
      })
    } catch {
      setLoadFailed(true)
    }
  }, [idToken])

  useEffect(() => { refreshSources() }, [refreshSources])

  const loadList = useCallback(async (selection: Selection | null, limit = PAGE) => {
    const seq = ++loadSeq.current
    if (!idToken || !selection) {
      setList(null)
      return
    }
    setListLoading(true)
    try {
      const page = await listAssets(idToken, { source: selection.source, kind: selection.kind, offset: 0, limit })
      if (seq !== loadSeq.current) return
      setList(page)
      setDetail((current) => (current ? page.assets.find((a) => a.ref === current.ref) ?? null : null))
    } catch {
      if (seq !== loadSeq.current) return
      setList({ assets: [], total: 0 })
      showToast(t("loadFailed"), "error")
    } finally {
      if (seq === loadSeq.current) setListLoading(false)
    }
  }, [idToken, showToast, t])

  useEffect(() => {
    imageRetried.current = false
    setDetail(null)
    setList(null)
    loadList(selected)
  }, [selected, loadList])

  // Presigned URLs expire after 15 minutes: the first broken image reloads the list once.
  const onImageError = () => {
    if (imageRetried.current) return
    imageRetried.current = true
    loadList(selected, Math.min(MAX_PAGE, Math.max(PAGE, list?.assets.length ?? PAGE)))
  }

  const showMore = async () => {
    if (!idToken || !selected || !list) return
    setLoadingMore(true)
    try {
      const page = await listAssets(idToken, { source: selected.source, kind: selected.kind, offset: list.assets.length, limit: PAGE })
      setList((prev) => {
        if (!prev) return page
        const known = new Set(prev.assets.map((a) => a.ref))
        return { assets: [...prev.assets, ...page.assets.filter((a) => !known.has(a.ref))], total: page.total }
      })
    } catch {
      showToast(t("loadFailed"), "error")
    } finally {
      setLoadingMore(false)
    }
  }

  // What the agent finds: 300 ms after the last keystroke, one match per reference in query order.
  useEffect(() => {
    const q = query.trim()
    if (!q || !idToken) {
      setSearch(null)
      setSearching(false)
      setSearchFailed(false)
      return
    }
    setSearching(true)
    let stale = false
    const timer = setTimeout(async () => {
      try {
        const answer = await searchAssets(idToken, q)
        if (stale) return
        const seen = new Set<string>()
        const matches: SearchMatch[] = []
        for (const result of answer.results ?? []) {
          for (const match of result.matches) {
            if (seen.has(match.ref)) continue
            seen.add(match.ref)
            matches.push(match)
          }
        }
        setSearch({ query: q, matches, warning: !!answer.warning })
        setSearchFailed(false)
      } catch {
        if (stale) return
        setSearch(null)
        setSearchFailed(true)
      } finally {
        if (!stale) setSearching(false)
      }
    }, SEARCH_DEBOUNCE_MS)
    return () => {
      stale = true
      clearTimeout(timer)
    }
  }, [query, idToken])

  /** Fetch the stored names of `sources` not known yet (a missing source has none). */
  const knowNames = useCallback(async (sources: string[]): Promise<Record<string, string[]>> => {
    const known = { ...existingRef.current }
    const missing = sources.filter((s) => s && !(s in known))
    if (missing.length === 0 || !idToken) return known
    await Promise.all(missing.map(async (source) => {
      try {
        known[source] = await assetNames(idToken, source)
      } catch {
        known[source] = []
      }
    }))
    existingRef.current = known
    setExistingNames(known)
    return known
  }, [idToken])

  /** Sort dropped / pasted / picked files into tray rows with their initial values. */
  const addToTray = useCallback(async (raws: RawFile[]) => {
    if (!overview || !idToken) return
    const rules = overview.rules
    setTrayOpen(true)
    const collected = await collectFiles(raws, rules, { already: trayRowsRef.current.length })
    const fallback = lastSource || (selected?.kind === "user" ? selected.source : "")
    const drafts = draftRows(collected.files, collected.manifests, { rules, lastSource: fallback, counter: nameCounter.current })
    const known = await knowNames([...new Set(drafts.map((d) => d.source))])
    const taken: Record<string, string[]> = {}
    for (const [source, names] of Object.entries(known)) taken[source] = [...names]
    for (const row of trayRowsRef.current) (taken[row.source] ??= []).push(row.name)
    assignUniqueNames(drafts, taken)
    const rows: TrayRow[] = drafts.map((draft) => ({
      id: newUploadId(),
      file: draft.file,
      fileName: draft.fileName,
      ext: draft.ext,
      name: draft.name,
      source: draft.source,
      tags: draft.tags,
      description: draft.description,
      kind: draft.kind,
      background: draft.background,
      state: "queued",
      ...(IS_LOCAL ? { uploadId: newUploadId() } : {}),
      ...(draft.staleRef ? { staleRef: draft.staleRef } : {}),
    }))
    trayRowsRef.current = [...trayRowsRef.current, ...rows]
    setTrayRows((prev) => [...prev, ...rows])
    setSkipped((prev) => [...prev, ...collected.skipped])
    setOverflow((prev) => prev + collected.overflow)
  }, [overview, idToken, lastSource, selected, knowNames])

  const closeTray = () => {
    setTrayOpen(false)
    setTrayRows([])
    setSkipped([])
    setOverflow(0)
    setExistingNames({})
    existingRef.current = {}
    const target = savedTo.current
    savedTo.current = null
    // A new selection object reloads the list even when the source stays the same.
    refreshSources(target ? { kind: "user", source: target } : selected ? { ...selected } : undefined)
  }

  const toggleSource = async (row: SourceRow, enabled: boolean) => {
    if (!idToken) return
    setToggling(row.source)
    try {
      const disabled = new Set(await setSourceEnabled(idToken, row.source, enabled))
      setOverview((prev) => prev && { ...prev, sources: prev.sources.map((s) => ({ ...s, enabled: !disabled.has(s.source) })) })
    } catch (e) {
      showToast(errorText(e), "error")
    } finally {
      setToggling(null)
    }
  }

  const removeSource = async (row: SourceRow) => {
    setSourceToDelete(null)
    if (!idToken) return
    try {
      await deleteSource(idToken, row.source)
      showToast(t("sourceDeleted", { source: row.source }))
      await refreshSources()
    } catch (e) {
      showToast(errorText(e), "error")
    }
  }

  const copyRef = async (ref: string) => {
    try {
      await navigator.clipboard.writeText(ref)
      showToast(t("refCopied", { ref }))
    } catch {
      showToast(t("copyFailed"), "error")
    }
  }

  const sources = overview?.sources ?? []
  const ownSources = sources.filter((s) => s.kind === "user")
  const selectedRow = selected ? sources.find((s) => s.kind === selected.kind && s.source === selected.source) : undefined
  const notice = IS_LOCAL && overview?.catalog_installed === false
    ? t("notices.catalogMissing")
    : sources.length > 0 && sources.every((s) => !s.enabled)
      ? t("notices.allDisabled")
      : null
  const paint = backgroundProps(bg)

  return (
    <AppShell>
      <AssetDropTarget onFiles={addToTray} disabled={!overview}>
        <div className="flex-1 overflow-y-auto">
          <div className="mx-auto max-w-6xl px-5 py-8 sm:px-8 sm:py-12">
            <div className="mb-6 flex flex-wrap items-start justify-between gap-4">
              <div>
                <h1 className="text-3xl font-semibold leading-tight tracking-[-0.03em]">{t("title")}</h1>
                <p className="mt-1 text-sm text-foreground-muted">{t("subtitle")}</p>
              </div>
              <div
                className="relative"
                onBlur={(e) => { if (!e.currentTarget.contains(e.relatedTarget as Node | null)) setAddMenu(false) }}
              >
                <button
                  type="button"
                  onClick={() => setAddMenu((open) => !open)}
                  disabled={!overview}
                  aria-expanded={addMenu}
                  aria-haspopup="menu"
                  className="flex items-center gap-1.5 rounded-lg bg-brand-teal/20 px-3 py-1.5 text-sm font-medium text-brand-teal hover:bg-brand-teal/30 disabled:opacity-40"
                >
                  <Upload className="h-4 w-4" />
                  {t("addAssets")}
                  <ChevronDown className="h-3.5 w-3.5" />
                </button>
                {addMenu && (
                  <div role="menu" className="absolute right-0 z-30 mt-1 flex w-44 flex-col rounded-lg border border-border bg-popover p-1 shadow-[var(--shadow-lift)]">
                    <button type="button" role="menuitem" onClick={() => { setAddMenu(false); fileInput.current?.click() }} className="rounded-md px-2 py-1.5 text-left text-sm hover:bg-foreground/[0.05]">
                      {t("addFiles")}
                    </button>
                    <button type="button" role="menuitem" onClick={() => { setAddMenu(false); folderInput.current?.click() }} className="rounded-md px-2 py-1.5 text-left text-sm hover:bg-foreground/[0.05]">
                      {t("addFolder")}
                    </button>
                  </div>
                )}
                <input
                  ref={fileInput}
                  type="file"
                  multiple
                  accept=".svg,.png,.jpg,.jpeg,.zip,image/svg+xml,image/png,image/jpeg,application/zip"
                  className="hidden"
                  data-testid="asset-file-input"
                  onChange={(e) => {
                    const raws = rawFilesFromInput(e.target.files ?? [])
                    e.target.value = ""
                    if (raws.length) addToTray(raws)
                  }}
                />
                <input
                  ref={(el) => {
                    folderInput.current = el
                    el?.setAttribute("webkitdirectory", "")
                  }}
                  type="file"
                  multiple
                  className="hidden"
                  onChange={(e) => {
                    const raws = rawFilesFromInput(e.target.files ?? [])
                    e.target.value = ""
                    if (raws.length) addToTray(raws)
                  }}
                />
              </div>
            </div>

            {notice && (
              <p role="status" className="mb-4 rounded-lg border border-amber-500/30 bg-amber-500/10 px-3 py-2 text-sm text-amber-600 dark:text-amber-300">
                {notice}
              </p>
            )}

            <section className="mb-6">
              <label htmlFor="asset-search" className="mb-1.5 block text-xs font-medium text-foreground-muted">{t("searchLabel")}</label>
              <div className="relative">
                <Search className="pointer-events-none absolute left-2.5 top-1/2 h-4 w-4 -translate-y-1/2 text-foreground-muted" />
                <input
                  id="asset-search"
                  type="search"
                  value={query}
                  onChange={(e) => setQuery(e.target.value)}
                  placeholder={t("searchPlaceholder")}
                  className="w-full rounded-lg border border-border bg-foreground/[0.03] py-2 pl-8 pr-8 text-sm outline-none placeholder:text-foreground-muted focus:border-brand-teal/40"
                />
                {query && (
                  <button
                    type="button"
                    onClick={() => setQuery("")}
                    className="absolute right-2 top-1/2 -translate-y-1/2 rounded p-0.5 text-foreground-muted hover:text-foreground"
                    aria-label={t("clearSearch")}
                  >
                    <X className="h-3.5 w-3.5" />
                  </button>
                )}
              </div>
              <p className="mt-1 text-xs text-foreground-muted">{t("searchDisabledNote")}</p>
              {search?.warning && (
                <p className="mt-1 text-xs text-amber-600 dark:text-amber-300">{IS_LOCAL ? t("notices.catalogMissing") : t("searchWarning")}</p>
              )}
              {searchFailed && <p className="mt-1 text-xs text-red-400">{t("searchFailed")}</p>}
              {query.trim() && (
                <div className="mt-3">
                  {searching && !search ? (
                    <p className="text-sm text-foreground-muted">{t("searching")}</p>
                  ) : search && search.matches.length === 0 ? (
                    <p className="text-sm text-foreground-muted">{t("searchNoResults", { query: search.query })}</p>
                  ) : search ? (
                    <ul className="grid grid-cols-2 gap-3 sm:grid-cols-4 lg:grid-cols-6" data-testid="search-results">
                      {search.matches.map((match) => (
                        <li key={match.ref} className="flex flex-col overflow-hidden rounded-lg border border-border">
                          <div className={`flex aspect-square items-center justify-center p-3 ${paint.className}`} style={paint.style}>
                            {match.url && <img src={match.url} alt={match.name} loading="lazy" className="max-h-full max-w-full object-contain" />}
                          </div>
                          <div className="flex items-center gap-1 px-2 py-1.5">
                            <div className="min-w-0 flex-1">
                              <p className="truncate text-xs text-foreground-secondary" title={match.ref}>{match.name}</p>
                              {match.sourceKind && (
                                <span className="rounded bg-foreground/[0.06] px-1 text-[11px] text-foreground-muted">{t(`kind.${match.sourceKind}`)}</span>
                              )}
                            </div>
                            <button
                              type="button"
                              onClick={() => copyRef(match.ref)}
                              className="rounded p-1 text-foreground-muted hover:text-foreground"
                              aria-label={t("copyRefAria", { ref: match.ref })}
                            >
                              <Copy className="h-3.5 w-3.5" />
                            </button>
                          </div>
                        </li>
                      ))}
                    </ul>
                  ) : null}
                </div>
              )}
            </section>

            {loadFailed ? (
              <div className="flex flex-col items-start gap-2">
                <p className="text-sm text-red-400">{t("loadFailed")}</p>
                <button type="button" onClick={() => refreshSources()} className="rounded-lg border border-border px-3 py-1.5 text-sm hover:bg-foreground/[0.04]">
                  {tAll("common.retry")}
                </button>
              </div>
            ) : !overview ? (
              <div className="grid grid-cols-3 gap-3 sm:grid-cols-6">
                {[...Array(6)].map((_, i) => <div key={i} className="aspect-square animate-pulse rounded-lg bg-foreground/[0.03]" />)}
              </div>
            ) : (
              <>
                {ownSources.length === 0 && (
                  <button
                    type="button"
                    onClick={() => fileInput.current?.click()}
                    className="mb-6 flex w-full flex-col items-center justify-center gap-3 rounded-xl border-2 border-dashed border-border px-6 py-12 text-center transition-colors hover:border-brand-teal/30 hover:bg-brand-teal/[0.03]"
                  >
                    <Upload className="h-8 w-8 text-brand-teal/40" />
                    <span className="text-sm font-medium">{t("emptyTitle")}</span>
                    <span className="max-w-md text-sm text-foreground-muted">{t("emptyGuidance")}</span>
                  </button>
                )}
                <div className="flex flex-col gap-6 md:flex-row">
                  <div className="md:w-60 md:shrink-0">
                    <SourceList
                      sources={sources}
                      selected={selected}
                      onSelect={(row) => setSelected({ kind: row.kind, source: row.source })}
                      onToggle={toggleSource}
                      onDelete={setSourceToDelete}
                      busy={toggling}
                    />
                  </div>
                  <div className="flex min-w-0 flex-1 flex-col gap-3">
                    {selectedRow && (
                      <div className="flex items-center justify-between gap-2">
                        <h2 className="truncate text-sm font-semibold">{selectedRow.source}</h2>
                        <BackgroundToggle value={bg} onChange={setBg} />
                      </div>
                    )}
                    {selectedRow && !selectedRow.enabled && (
                      <p role="status" className="rounded-lg border border-border bg-foreground/[0.04] px-3 py-2 text-sm text-foreground-secondary">
                        {t("disabledBanner")}
                      </p>
                    )}
                    {selectedRow?.description && <p className="text-xs text-foreground-muted">{selectedRow.description}</p>}
                    {listLoading && !list ? (
                      <div className="grid grid-cols-3 gap-3 sm:grid-cols-4 lg:grid-cols-6">
                        {[...Array(6)].map((_, i) => <div key={i} className="aspect-square animate-pulse rounded-lg bg-foreground/[0.03]" />)}
                      </div>
                    ) : list && selectedRow ? (
                      <AssetGrid
                        assets={list.assets}
                        total={list.total}
                        bg={bg}
                        selectedRef={detail?.ref ?? null}
                        loadingMore={loadingMore}
                        onSelect={setDetail}
                        onMore={showMore}
                        onImageError={onImageError}
                      />
                    ) : null}
                  </div>
                  {detail && idToken && (
                    <div className="md:w-80 md:shrink-0">
                      <AssetDetailPanel
                        key={detail.ref}
                        asset={detail}
                        rules={overview.rules}
                        idToken={idToken}
                        bg={bg}
                        onBgChange={setBg}
                        onClose={() => setDetail(null)}
                        onImageError={onImageError}
                        onNotify={showToast}
                        onUpdated={(before, after) => {
                          setList((prev) => prev && { ...prev, assets: prev.assets.map((a) => (a.ref === before.ref ? after : a)) })
                          setDetail(after)
                        }}
                        onDeleted={(asset) => {
                          setList((prev) => prev && { assets: prev.assets.filter((a) => a.ref !== asset.ref), total: Math.max(0, prev.total - 1) })
                          setDetail(null)
                          showToast(t("deleted", { name: asset.name }))
                          refreshSources()
                        }}
                      />
                    </div>
                  )}
                </div>
              </>
            )}
          </div>
        </div>

        {trayOpen && overview && idToken && (
          <ImportTray
            rows={trayRows}
            setRows={setTrayRows}
            skipped={skipped}
            overflow={overflow}
            rules={overview.rules}
            sources={sources}
            existingNames={existingNames}
            onSourceUsed={(source) => { knowNames([source]) }}
            idToken={idToken}
            bg={bg}
            onBgChange={setBg}
            onSaved={(saved) => {
              if (saved.length === 0) return
              const source = saved[saved.length - 1]
              savedTo.current = source
              setLastSource(source)
            }}
            onClose={closeTray}
          />
        )}
      </AssetDropTarget>

      <ConfirmDialog
        open={!!sourceToDelete}
        onOpenChange={(open) => { if (!open) setSourceToDelete(null) }}
        title={t("deleteSourceTitle", { source: sourceToDelete?.source ?? "" })}
        description={t("deleteSourceDescription", { count: sourceToDelete?.count ?? 0 })}
        confirmLabel={tAll("common.delete")}
        variant="destructive"
        onConfirm={() => sourceToDelete && removeSource(sourceToDelete)}
      />

      {toast && (
        <div
          role="status"
          className={`fixed bottom-6 left-1/2 z-[70] -translate-x-1/2 rounded-lg px-4 py-2.5 text-sm font-medium shadow-lg animate-in fade-in slide-in-from-bottom-2 duration-200 ${
            toast.type === "error" ? "border border-red-500/20 bg-red-500/20 text-red-300" : "border border-brand-teal/20 bg-brand-teal/20 text-brand-teal"
          }`}
        >
          {toast.message}
        </div>
      )}
    </AppShell>
  )
}
