// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
"use client"

/**
 * "Add assets": a large dialog over the Assets page. Empty, it is one drop target with "Choose
 * files" / "Choose a folder". With files, a six-column grid under the header (Cancel, the
 * title with the count, Save; then the destination, the tags every file gets from its folder
 * name and "Select all"); selecting files shows the selection bar; opening one switches the
 * content to that file. Esc never closes the dialog and neither does a click outside it: Esc
 * steps back one level (the confirm, the bar's panel, the opened file, the selection) and only
 * Cancel closes, asking first when something was entered.
 */

import { useCallback, useEffect, useMemo, useRef, useState, type DragEvent, type KeyboardEvent, type MutableRefObject } from "react"
import { useTranslations } from "next-intl"
import * as DialogPrimitive from "@radix-ui/react-dialog"
import { ArrowLeft, Upload, X } from "lucide-react"
import { cn } from "@/lib/utils"
import { rawFilesFromDataTransfer, rawFilesFromInput } from "@/lib/assets/collectFiles"
import { firstWithSameContent } from "@/lib/assets/contentHash"
import type { RulesPayload, SourceRow } from "@/services/assetService"
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip"
import { DestinationPicker } from "@/components/assets/DestinationPicker"
import { SelectionBar, type BarPop } from "@/components/assets/SelectionBar"
import { TrayDetail } from "@/components/assets/TrayDetail"
import { TrayGrid } from "@/components/assets/TrayGrid"
import { autoTags, groupsOf, isDirty, screenOrder, type ImportRow } from "@/components/assets/importRow"
import type { UseAssetImport } from "@/components/assets/useAssetImport"

const ACCEPT = ".svg,.png,.jpg,.jpeg,.zip,image/svg+xml,image/png,image/jpeg,application/zip"

function carriesFiles(dt: DataTransfer | null): boolean {
  return !!dt && Array.from(dt.types ?? []).includes("Files")
}

export function AddAssetsDialog({ imp, rules, sources, allSources, disabledSources }: {
  imp: UseAssetImport
  rules: RulesPayload
  /** The user's sources that can take new assets. */
  sources: readonly SourceRow[]
  /** Every source name. */
  allSources: readonly string[]
  /** Names of turned-off sources. */
  disabledSources: ReadonlySet<string>
}) {
  const t = useTranslations("assetAdd")
  // Keys are handled on the dialog box itself: when a focused popover or tile goes away,
  // Radix moves the focus to the box, and Esc / ⌘A must still work from there.
  const keys = useRef<((e: KeyboardEvent<HTMLDivElement>) => void) | null>(null)
  return (
    <DialogPrimitive.Root open={imp.open}>
      <DialogPrimitive.Portal>
        <DialogPrimitive.Overlay
          className="fixed inset-0 z-50 bg-black/30 animate-in fade-in-0 duration-200 dark:bg-black/50"
          onDragOver={(e) => { if (carriesFiles(e.dataTransfer)) e.preventDefault() }}
          onDrop={(e) => {
            if (!carriesFiles(e.dataTransfer)) return
            e.preventDefault()
            e.stopPropagation()
            if (imp.saving) return
            rawFilesFromDataTransfer(e.dataTransfer).then((raws) => { if (raws.length) imp.addFiles(raws) })
          }}
        />
        <DialogPrimitive.Content
          aria-describedby={undefined}
          onEscapeKeyDown={(e) => e.preventDefault()}
          onInteractOutside={(e) => e.preventDefault()}
          onKeyDown={(e) => keys.current?.(e)}
          className="fixed left-1/2 top-1/2 z-50 flex h-[90vh] w-[min(90vw,1200px)] -translate-x-1/2 -translate-y-1/2 flex-col overflow-hidden rounded-[20px] border border-border bg-background text-foreground shadow-[var(--shadow-float)] outline-none animate-in fade-in-0 slide-in-from-bottom-2 duration-200"
        >
          <DialogPrimitive.Title className="sr-only">{t("title")}</DialogPrimitive.Title>
          <DialogBody imp={imp} rules={rules} sources={sources} allSources={allSources} disabledSources={disabledSources} keys={keys} />
        </DialogPrimitive.Content>
      </DialogPrimitive.Portal>
    </DialogPrimitive.Root>
  )
}

function DialogBody({ imp, rules, sources, allSources, disabledSources, keys }: {
  imp: UseAssetImport
  rules: RulesPayload
  sources: readonly SourceRow[]
  allSources: readonly string[]
  disabledSources: ReadonlySet<string>
  keys: MutableRefObject<((e: KeyboardEvent<HTMLDivElement>) => void) | null>
}) {
  const t = useTranslations("assetAdd")
  const tAll = useTranslations()
  const tMeta = useTranslations("assetMeta")
  const [selection, setSelection] = useState<ReadonlySet<string>>(new Set())
  const [detail, setDetail] = useState<{ id: string; sequence: string[] } | null>(null)
  const [confirm, setConfirm] = useState(false)
  const [barPop, setBarPop] = useState<BarPop>(null)
  const [drag, setDrag] = useState(false)
  const [shortcut, setShortcut] = useState("Ctrl+V")
  const anchor = useRef<string | null>(null)
  const depth = useRef(0)
  const body = useRef<HTMLDivElement | null>(null)
  const gridScroll = useRef(0)
  const returnTo = useRef<string | null>(null)
  const fileInput = useRef<HTMLInputElement | null>(null)
  const folderInput = useRef<HTMLInputElement | null>(null)
  const keepRef = useRef<HTMLButtonElement | null>(null)

  useEffect(() => {
    if (/Mac|iPhone|iPad/.test(navigator.platform || navigator.userAgent)) setShortcut("⌘V")
  }, [])
  useEffect(() => { if (confirm) keepRef.current?.focus() }, [confirm])

  const { rows, saving, loading } = imp
  const order = useMemo(() => screenOrder(rows), [rows])
  const groups = useMemo(() => groupsOf(rows), [rows])
  const rowsById = useMemo(() => new Map(rows.map((r) => [r.id, r])), [rows])
  const selected = useMemo(() => order.filter((r) => selection.has(r.id)), [order, selection])
  const sameContent = useMemo(() => {
    const out = new Map<string, string>()
    for (const [id, first] of firstWithSameContent(rows)) out.set(id, rowsById.get(first)?.displayName ?? "")
    return out
  }, [rows, rowsById])
  const tops = useMemo(
    () => [...new Set(rows.map((r) => r.top).filter((top): top is string => top !== null))].filter((top) => !imp.folderOff.has(top)),
    [rows, imp.folderOff],
  )
  const empty = rows.length === 0 && !loading && imp.skipped.length === 0
  const allSelected = rows.length > 0 && rows.every((r) => selection.has(r.id))
  const openRow = detail ? rowsById.get(detail.id) : undefined

  const kindLabel = useCallback((v: string) => (tMeta.has(`kinds.${v}`) ? tMeta(`kinds.${v}`) : v), [tMeta])
  const metaOf = useCallback((row: ImportRow) => [
    row.kind ? kindLabel(row.kind) : "",
    row.background === "both" ? t("grid.bothShort") : row.background ? tMeta(`backgrounds.${row.background}`) : "",
    ...row.ownTags,
  ].filter(Boolean).join(" · "), [kindLabel, t, tMeta])

  // Rows that were removed leave the selection.
  useEffect(() => {
    setSelection((prev) => {
      const next = new Set([...prev].filter((id) => rowsById.has(id)))
      return next.size === prev.size ? prev : next
    })
  }, [rowsById])

  // Back from a file: the grid scroll position comes back and the file's tile gets the focus.
  useEffect(() => {
    if (detail || !body.current) return
    body.current.scrollTop = gridScroll.current
    const id = returnTo.current
    returnTo.current = null
    if (id) {
      const tile = body.current.querySelector<HTMLElement>(`[data-tile="${id}"]`)
      tile?.focus({ preventScroll: true })
      tile?.scrollIntoView?.({ block: "nearest" })
    }
  }, [detail])

  const orderRef = useRef(order)
  const selectionRef = useRef(selection)
  const savingRef = useRef(!!saving)
  useEffect(() => { orderRef.current = order; selectionRef.current = selection; savingRef.current = !!saving })

  // A save queued while loading starts later: an opened file goes back to the list then,
  // so nothing stays editable while the files upload.
  const isSaving = !!saving
  useEffect(() => {
    if (!isSaving) return
    setBarPop(null)
    setDetail(null)
  }, [isSaving])

  const toggle = useCallback((id: string, shift: boolean) => {
    if (savingRef.current) return
    const ids = orderRef.current.map((r) => r.id)
    setSelection((prev) => {
      const next = new Set(prev)
      if (shift && anchor.current && ids.includes(anchor.current)) {
        const [a, b] = [ids.indexOf(anchor.current), ids.indexOf(id)].sort((x, y) => x - y)
        for (const x of ids.slice(a, b + 1)) next.add(x)
      } else if (next.has(id)) {
        next.delete(id)
      } else {
        next.add(id)
      }
      return next
    })
    anchor.current = id
  }, [])
  const openDetail = useCallback((id: string) => {
    gridScroll.current = body.current?.scrollTop ?? 0
    setBarPop(null)
    setDetail({ id, sequence: orderRef.current.map((r) => r.id) })
  }, [])
  const onTileClick = useCallback((id: string, shift: boolean) => {
    // While saving, the files are fixed: nothing opens or gets selected.
    if (savingRef.current) return
    if (selectionRef.current.size > 0 || shift) toggle(id, shift)
    else openDetail(id)
  }, [toggle, openDetail])

  const backToList = useCallback(() => {
    setDetail((d) => {
      returnTo.current = d?.id ?? null
      return null
    })
  }, [])
  const step = (dir: 1 | -1) => {
    if (!detail) return
    const live = detail.sequence.filter((id) => rowsById.has(id))
    const j = live.indexOf(detail.id) + dir
    if (j < 0) return
    if (j >= live.length) return backToList()
    setDetail({ ...detail, id: live[j] })
  }
  const removeOpen = () => {
    if (!detail) return
    const live = detail.sequence.filter((id) => rowsById.has(id) && id !== detail.id)
    const at = detail.sequence.filter((id) => rowsById.has(id)).indexOf(detail.id)
    imp.removeRows([detail.id])
    if (live.length === 0) setDetail(null)
    else setDetail({ sequence: live, id: live[Math.min(at, live.length - 1)] })
  }
  const selectAll = (on: boolean) => {
    setBarPop(null)
    setSelection(on ? new Set(rows.map((r) => r.id)) : new Set())
  }
  const cancel = () => {
    if (isDirty(rows, imp.folderOff)) setConfirm(true)
    else imp.cancel()
  }

  const onKeyDown = (e: KeyboardEvent<HTMLDivElement>) => {
    const inField = !!(e.target as HTMLElement).closest("input, textarea")
    if ((e.metaKey || e.ctrlKey) && !e.altKey && e.key.toLowerCase() === "a" && !inField) {
      e.preventDefault()
      if (detail || saving || rows.length === 0) return
      selectAll(true)
      return
    }
    if (e.key !== "Escape") return
    if (confirm) setConfirm(false)
    else if (barPop) setBarPop(null)
    else if (detail) backToList()
    else if (selection.size) setSelection(new Set())
  }
  useEffect(() => { keys.current = onKeyDown })

  const pickedFiles = (files: FileList | null) => {
    const raws = rawFilesFromInput(files ?? [])
    if (raws.length) imp.addFiles(raws)
  }
  const onDragEnter = (e: DragEvent) => {
    if (!carriesFiles(e.dataTransfer)) return
    depth.current += 1
    setDrag(true)
  }
  const onDragOver = (e: DragEvent) => {
    if (!carriesFiles(e.dataTransfer)) return
    e.preventDefault()
    e.dataTransfer.dropEffect = saving ? "none" : "copy"
  }
  const onDragLeave = (e: DragEvent) => {
    if (!carriesFiles(e.dataTransfer)) return
    depth.current = Math.max(0, depth.current - 1)
    if (depth.current === 0) setDrag(false)
  }
  const onDrop = (e: DragEvent) => {
    if (!carriesFiles(e.dataTransfer)) return
    e.preventDefault()
    e.stopPropagation()
    depth.current = 0
    setDrag(false)
    if (saving) return
    rawFilesFromDataTransfer(e.dataTransfer).then((raws) => { if (raws.length) imp.addFiles(raws) })
  }

  const destinationRow = sources.find((s) => s.source === imp.destination)
  const picker = (
    <DestinationPicker
      destination={imp.destination}
      isNew={imp.destinationIsNew}
      newSource={imp.newSource}
      sources={sources}
      allSources={allSources}
      rules={rules}
      disabledTarget={!!destinationRow && disabledSources.has(destinationRow.source)}
      disabled={!!saving}
      onChoose={imp.setDestination}
    />
  )
  const ghost = "inline-flex h-9 items-center justify-center gap-1.5 whitespace-nowrap rounded-full px-4 font-medium text-foreground-secondary transition-colors hover:bg-background-hover hover:text-foreground"
  const secondary = "inline-flex items-center justify-center gap-1.5 whitespace-nowrap rounded-full border border-border-hover font-medium text-foreground transition-colors hover:bg-background-hover"
  const pct = saving ? Math.round((saving.done / Math.max(1, saving.total)) * 100) : 0
  const loadPct = loading ? Math.round((loading.done / Math.max(1, loading.total)) * 100) : 0
  const sizeMb = Math.round(rules.maxAssetBytes / (1024 * 1024))
  const formats = Object.keys(rules.formats).map((f) => f.toUpperCase()).join(" / ")

  const lead = detail ? (
    <button type="button" onClick={backToList} className="inline-flex h-9 items-center gap-1.5 rounded-full pl-2.5 pr-3.5 font-medium text-foreground-secondary hover:bg-background-hover hover:text-foreground">
      <ArrowLeft className="h-4 w-4" />
      {t("back")}
    </button>
  ) : (
    <>
      <button type="button" onClick={cancel} disabled={!!saving} aria-expanded={confirm && !saving} className={cn(ghost, "disabled:pointer-events-none disabled:opacity-35")}>{tAll("common.cancel")}</button>
      {confirm && !saving && (
        <div role="alertdialog" aria-label={t("confirm.message")} className="absolute left-0 top-[calc(100%+6px)] z-40 grid w-max gap-3 rounded-2xl border border-border bg-popover px-4 py-3.5 text-popover-foreground shadow-[var(--shadow-float)]">
          <span className="text-sm">{t("confirm.message")}</span>
          <div className="flex gap-2">
            <button type="button" onClick={imp.cancel} className={cn(secondary, "h-8 px-3.5 text-sm")}>{t("confirm.discard")}</button>
            <button type="button" ref={keepRef} onClick={() => setConfirm(false)} className={cn(secondary, "h-8 px-3.5 text-sm")}>{t("confirm.keep")}</button>
          </div>
        </div>
      )}
    </>
  )
  const trail = empty ? null : detail ? (
    <button type="button" onClick={backToList} className={cn(secondary, "h-9 px-4")}>{t("done")}</button>
  ) : (
    <button
      type="button"
      onClick={imp.save}
      disabled={rows.length === 0 && !loading}
      className="inline-flex h-9 min-w-[132px] items-center justify-center whitespace-nowrap rounded-full bg-primary px-4 font-medium tabular-nums text-primary-foreground transition-opacity hover:opacity-90 disabled:opacity-35"
    >
      {saving ? t("saving", { done: saving.done, total: saving.total })
        : imp.saveQueued ? t("saveAfterLoad")
          : t("save", { count: rows.length })}
    </button>
  )

  return (
    <div
      className="relative flex min-h-0 flex-1 flex-col text-sm"
      onDragEnter={onDragEnter}
      onDragOver={onDragOver}
      onDragLeave={onDragLeave}
      onDrop={onDrop}
    >
      <header className="relative flex-none px-8 pb-1 pt-[22px]">
        <div className="grid min-h-10 grid-cols-[minmax(0,1fr)_auto_minmax(0,1fr)] items-center gap-4">
          <div className="relative -ml-3 flex items-center justify-self-start">{lead}</div>
          <div className="flex items-baseline gap-2">
            <h1 className="text-xl font-semibold leading-[1.3] tracking-[-0.02em]">{t("title")}</h1>
            {!empty && <span className="text-xl tabular-nums text-foreground-muted">{t("count", { count: rows.length })}</span>}
          </div>
          <div className="relative flex items-center justify-self-end">{trail}</div>
        </div>
        {!detail && (
          <div className="flex min-h-[52px] flex-wrap items-center gap-x-6 gap-y-2 pt-1.5">
            {picker}
            {!empty && tops.length > 0 && (
              <div className="flex items-center gap-2" data-testid="folder-tags">
                <span className="text-sm text-foreground-muted">{t("allFilesTags.label")}</span>
                {tops.map((top) => (
                  <span key={top} className="inline-flex h-[26px] items-center gap-0.5 whitespace-nowrap rounded-full border border-border-hover pl-2.5 pr-1 text-xs">
                    {top}
                    <button
                      type="button"
                      onClick={() => imp.removeFolderTag(top)}
                      disabled={!!saving}
                      aria-label={t("allFilesTags.removeAria", { tag: top })}
                      className="inline-flex h-[18px] w-[18px] items-center justify-center rounded-full text-foreground-muted hover:text-foreground disabled:pointer-events-none disabled:opacity-35"
                    >
                      <X className="h-3 w-3" strokeWidth={2.2} />
                    </button>
                  </span>
                ))}
                <span className="text-xs text-foreground-muted">{t("allFilesTags.fromFolder")}</span>
              </div>
            )}
            {!empty && (
              <div className="ml-auto flex items-center gap-4">
                {loading && (
                  <span role="status" className="inline-flex items-center gap-2.5 tabular-nums text-foreground-muted">
                    <span aria-hidden className="h-1 w-14 overflow-hidden rounded-sm bg-border">
                      <span className="block h-full bg-foreground-muted transition-[width] duration-200" style={{ width: `${loadPct}%` }} />
                    </span>
                    {t("loading", { done: loading.done, total: loading.total })}
                  </span>
                )}
                {!saving && rows.length > 0 && (
                  <button type="button" onClick={() => selectAll(!allSelected)} className={cn(ghost, "h-8 px-3.5")}>
                    {allSelected ? t("clearSelection") : t("selectAll")}
                  </button>
                )}
              </div>
            )}
          </div>
        )}
        {saving && (
          <div className="absolute inset-x-8 bottom-0 h-0.5 overflow-hidden rounded-sm bg-border">
            <span className="block h-full bg-primary transition-[width] duration-100" style={{ width: `${pct}%` }} />
          </div>
        )}
      </header>

      {empty ? (
        <div className="flex min-h-0 flex-1 flex-col px-8 pb-8 pt-1.5">
          <div
            className={cn(
              "flex flex-1 flex-col items-center justify-center gap-3 rounded-[20px] border-[1.5px] text-center text-foreground-secondary transition-colors",
              drag ? "border-solid border-foreground-muted bg-background-hover" : "border-dashed border-border-hover",
            )}
          >
            <Upload className="mb-1 h-7 w-7 text-foreground-muted" strokeWidth={1.6} />
            <div className="text-[15px] font-medium text-foreground">{drag ? t("entry.release") : t("entry.title")}</div>
            <div className="mt-1 flex gap-2">
              <button type="button" onClick={() => fileInput.current?.click()} className={cn(secondary, "h-9 px-4")}>{t("entry.pickFiles")}</button>
              <button type="button" onClick={() => folderInput.current?.click()} className={cn(secondary, "h-9 px-4")}>{t("entry.pickFolder")}</button>
            </div>
            <div className="mt-1 flex items-center gap-2 text-xs text-foreground-muted">
              {t("entry.line", { shortcut })}
              <Tooltip>
                <TooltipTrigger asChild>
                  <button
                    type="button"
                    aria-label={t("entry.formatsHelp", { formats, size: sizeMb })}
                    className="h-[18px] w-[18px] shrink-0 rounded-full border border-border-hover text-center text-xs leading-4 text-foreground-muted hover:border-foreground-muted hover:text-foreground"
                  >
                    ?
                  </button>
                </TooltipTrigger>
                <TooltipContent side="bottom" className="max-w-xs">{t("entry.formatsHelp", { formats, size: sizeMb })}</TooltipContent>
              </Tooltip>
            </div>
          </div>
        </div>
      ) : (
        <div ref={body} className="min-h-0 flex-1 overflow-auto px-8 pb-[120px] pt-1.5">
          <div key={detail ? "detail" : "grid"} className="animate-in fade-in duration-200">
            {detail && openRow ? (
              <TrayDetail
                key={openRow.id}
                row={openRow}
                sequence={detail.sequence.filter((id) => rowsById.has(id))}
                rowsById={rowsById}
                referenceKey={imp.keys.get(openRow.id) ?? ""}
                sameAs={sameContent.get(openRow.id)}
                autoTags={autoTags(openRow, imp.folderOff, imp.kindWordSet)}
                pool={imp.tagPool}
                kindWords={imp.kindWords}
                bgWords={imp.bgWords}
                rules={rules}
                onChange={(change) => imp.updateRow(openRow.id, change)}
                onStep={step}
                onJump={(id) => setDetail({ ...detail, id })}
                onBack={backToList}
                onRemove={removeOpen}
                onTagAdded={imp.noteTag}
              />
            ) : (
              <TrayGrid
                rows={order}
                groups={groups}
                selection={selection}
                sameContent={sameContent}
                metaOf={metaOf}
                skipped={imp.skipped}
                overflow={imp.overflow}
                rules={rules}
                saving={!!saving}
                onTileClick={onTileClick}
                onCheck={toggle}
                onSelectGroup={(ids) => {
                  anchor.current = null
                  const prev = selectionRef.current
                  const next = new Set(prev)
                  if (ids.every((id) => prev.has(id))) {
                    for (const id of ids) next.delete(id)
                    setBarPop(null)
                  } else {
                    for (const id of ids) next.add(id)
                  }
                  setSelection(next)
                }}
                onAddFiles={() => fileInput.current?.click()}
              />
            )}
          </div>
        </div>
      )}

      {!detail && !saving && selected.length > 0 && (
        <SelectionBar
          rows={selected}
          taken={new Set([...rows.filter((r) => !selection.has(r.id)).map((r) => r.displayName), ...imp.destinationKeys])}
          pop={barPop}
          onPop={setBarPop}
          rules={rules}
          pool={imp.tagPool}
          kindWords={imp.kindWords}
          bgWords={imp.bgWords}
          onUpdate={(change) => imp.updateRows(selected.map((r) => r.id), change)}
          onRemove={() => { imp.removeRows(selected.map((r) => r.id)); setSelection(new Set()); setBarPop(null) }}
          onClear={() => { setSelection(new Set()); setBarPop(null) }}
          onTagAdded={imp.noteTag}
        />
      )}

      {drag && !empty && !saving && (
        <div className="pointer-events-none absolute inset-0 z-[45] flex flex-col items-center justify-center gap-2 rounded-[inherit] text-foreground-secondary animate-in fade-in duration-100 before:absolute before:inset-3 before:rounded-2xl before:border-[1.5px] before:border-foreground-muted" style={{ background: "color-mix(in oklab, var(--background) 88%, transparent)" }}>
          <Upload className="h-7 w-7 text-foreground-muted" strokeWidth={1.6} />
          <span className="text-[15px] font-medium text-foreground">{t("dropMore.title")}</span>
          <span className="text-xs text-foreground-muted">{t("dropMore.hint", { count: rows.length })}</span>
        </div>
      )}

      <input
        ref={fileInput}
        type="file"
        multiple
        accept={ACCEPT}
        className="hidden"
        data-testid="dialog-file-input"
        onChange={(e) => { pickedFiles(e.target.files); e.target.value = "" }}
      />
      <input
        ref={(el) => {
          folderInput.current = el
          el?.setAttribute("webkitdirectory", "")
        }}
        type="file"
        multiple
        className="hidden"
        data-testid="dialog-folder-input"
        onChange={(e) => { pickedFiles(e.target.files); e.target.value = "" }}
      />
    </div>
  )
}
