// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
"use client"

/**
 * The import tray (design §8.3): every dropped, pasted or picked file waits here as a row
 * with its initial name, tags, description and destination. The user edits rows one by one
 * or in bulk (selection with Shift ranges and "Select all", then "Add tag" / "Change
 * destination" / "Set kind" / "Set intended background"), and saves the rows without problems. Saving goes through `saveRows`, which
 * reports each row's state; rows with a fixable reason offer "Save again". "Close" hands
 * control back to the page, which refreshes its list.
 */

import { useMemo, useRef, useState, type Dispatch, type MouseEvent, type SetStateAction } from "react"
import { useTranslations } from "next-intl"
import { X } from "lucide-react"
import { IS_LOCAL } from "@/lib/mode"
import { defaultApi, saveRows } from "@/lib/assets/importQueue"
import { RETRYABLE_CODES, rejectKey } from "@/lib/assets/rejectReason"
import type { SkippedFile } from "@/lib/assets/collectFiles"
import type { RulesPayload, SourceRow } from "@/services/assetService"
import { TrayItem } from "@/components/assets/TrayItem"
import { SourcePicker } from "@/components/assets/SourcePicker"
import { AssetKindSelect } from "@/components/assets/AssetKindSelect"
import { AssetBackgroundButtons } from "@/components/assets/AssetBackgroundButtons"
import { BeforeAfter } from "@/components/assets/BeforeAfter"
import { BackgroundToggle, type PreviewBackground } from "@/components/assets/BackgroundToggle"
import { hasIssues, rowIssues, type TrayRow } from "@/components/assets/trayRow"

export function ImportTray({
  rows, setRows, skipped, overflow, rules, sources, existingNames, onSourceUsed, idToken, bg, onBgChange, onSaved, onClose,
}: {
  rows: TrayRow[]
  setRows: Dispatch<SetStateAction<TrayRow[]>>
  skipped: SkippedFile[]
  overflow: number
  rules: RulesPayload
  /** Every source of the page (own ones become destinations; disabled ones get the warning). */
  sources: readonly SourceRow[]
  /** Names already stored, by source (`GET /assets/names`). */
  existingNames: Readonly<Record<string, readonly string[]>>
  /** A row now points at `source`: the page fetches its names when it does not know them. */
  onSourceUsed: (source: string) => void
  idToken: string
  bg: PreviewBackground
  onBgChange: (bg: PreviewBackground) => void
  /** Sources that received assets in a save, in row order. */
  onSaved: (sources: string[]) => void
  onClose: () => void
}) {
  const t = useTranslations("assetTray")
  const tAll = useTranslations()
  const [selected, setSelected] = useState<Set<string>>(new Set())
  const [bulkTag, setBulkTag] = useState("")
  const [bulkSource, setBulkSource] = useState("")
  const [bulkKind, setBulkKind] = useState("")
  const [bulkBackground, setBulkBackground] = useState("")
  const [saving, setSaving] = useState(false)
  const [saved, setSaved] = useState(false)
  const [changesOf, setChangesOf] = useState<string | null>(null)
  const anchor = useRef<number | null>(null)

  const disabledSources = useMemo(() => new Set(sources.filter((s) => !s.enabled).map((s) => s.source)), [sources])
  const sourceOptions = useMemo(() => {
    const own = sources.filter((s) => s.kind === "user" && !s.conflict).map((s) => s.source)
    const fromRows = rows.map((r) => r.source).filter(Boolean)
    return [...new Set([...own, ...fromRows, ...(bulkSource ? [bulkSource] : [])])].sort()
  }, [sources, rows, bulkSource])
  const issues = useMemo(
    () => new Map(rows.map((row) => [row.id, rowIssues(row, rows, existingNames, rules)])),
    [rows, existingNames, rules],
  )

  // Rows never saved, and rejected rows whose reason the user can fix.
  const pending = rows.filter((r) => r.state === "queued" || (r.state === "rejected" && !!r.code && RETRYABLE_CODES.has(r.code)))
  const savable = pending.filter((r) => !hasIssues(issues.get(r.id) ?? {}))
  const okCount = rows.filter((r) => r.state === "available").length
  const ngCount = rows.filter((r) => r.state === "rejected").length
  const editable = rows.filter((r) => r.state !== "available")
  const allSelected = editable.length > 0 && editable.every((r) => selected.has(r.id))

  const update = (id: string, change: Partial<TrayRow>) => {
    if (change.source) onSourceUsed(change.source)
    setRows((prev) => prev.map((r) => (r.id === id ? { ...r, ...change } : r)))
  }

  const toggleSelect = (index: number) => (event: MouseEvent<HTMLInputElement>) => {
    const row = rows[index]
    const next = new Set(selected)
    const on = !selected.has(row.id)
    if (event.shiftKey && anchor.current !== null) {
      const [from, to] = anchor.current < index ? [anchor.current, index] : [index, anchor.current]
      for (const r of rows.slice(from, to + 1)) {
        if (r.state === "available") continue
        if (on) next.add(r.id)
        else next.delete(r.id)
      }
    } else if (on) {
      next.add(row.id)
    } else {
      next.delete(row.id)
    }
    anchor.current = index
    setSelected(next)
  }

  const applyTag = () => {
    const tags = bulkTag.split(",").map((tag) => tag.trim()).filter(Boolean)
    if (tags.length === 0) return
    setRows((prev) => prev.map((r) => {
      if (!selected.has(r.id) || r.state === "available") return r
      const seen = new Set(r.tags.map((tag) => tag.toLowerCase()))
      const added = tags.filter((tag) => !seen.has(tag.toLowerCase()))
      return added.length ? { ...r, tags: [...r.tags, ...added] } : r
    }))
    setBulkTag("")
  }

  const applySource = () => {
    if (!bulkSource) return
    onSourceUsed(bulkSource)
    setRows((prev) => prev.map((r) => (selected.has(r.id) && r.state !== "available" ? { ...r, source: bulkSource } : r)))
  }

  /** Set `change` on the selected rows not stored yet ("" clears the value). */
  const applyToSelected = (change: Partial<TrayRow>) => {
    setRows((prev) => prev.map((r) => (selected.has(r.id) && r.state !== "available" ? { ...r, ...change } : r)))
  }

  /** Save `targets` (copies: `saveRows` changes its rows in place and reports each change). */
  const save = async (targets: TrayRow[]) => {
    if (targets.length === 0 || saving) return
    setSaving(true)
    const work: TrayRow[] = targets.map((r) => ({ ...r }))
    const mode = IS_LOCAL ? "local" : "cloud"
    try {
      await saveRows(work, {
        mode,
        api: defaultApi(mode, idToken),
        onUpdate: (row) => {
          const copy = { ...(row as TrayRow) }
          setRows((prev) => prev.map((r) => (r.id === copy.id ? copy : r)))
        },
      })
    } finally {
      setSaving(false)
      setSaved(true)
      setSelected(new Set())
      onSaved(work.filter((r) => r.state === "available").map((r) => r.source))
    }
  }

  const changesRow = changesOf ? rows.find((r) => r.id === changesOf) : undefined

  return (
    <div className="fixed inset-0 z-50 flex justify-end bg-black/50">
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="import-tray-title"
        className="flex h-full w-full max-w-3xl flex-col border-l border-border bg-popover shadow-[var(--shadow-lift)]"
      >
        <div className="flex items-center justify-between gap-3 border-b border-border px-4 py-3">
          <div className="flex items-baseline gap-2">
            <h2 id="import-tray-title" className="text-sm font-semibold">{t("title")}</h2>
            <span className="text-xs text-foreground-muted">{t("fileCount", { count: rows.length })}</span>
          </div>
          <div className="flex items-center gap-2">
            <BackgroundToggle value={bg} onChange={onBgChange} />
            <button
              type="button"
              onClick={onClose}
              disabled={saving}
              className="rounded-md p-1 text-foreground-muted hover:text-foreground disabled:opacity-40"
              aria-label={tAll("common.close")}
            >
              <X className="h-4 w-4" />
            </button>
          </div>
        </div>

        {saved && !saving && (
          <p role="status" className="border-b border-border bg-foreground/[0.03] px-4 py-2 text-sm">
            {t("summary", { ok: okCount, ng: ngCount })}
          </p>
        )}

        {editable.length > 0 && (
          <div className="flex flex-wrap items-center gap-3 border-b border-border px-4 py-2">
            <label className="flex items-center gap-1.5 text-xs">
              <input
                type="checkbox"
                checked={allSelected}
                disabled={saving}
                onChange={() => setSelected(allSelected ? new Set() : new Set(editable.map((r) => r.id)))}
                className="h-4 w-4"
              />
              {t("selectAll")}
            </label>
            {selected.size > 0 && (
              <>
                <span className="text-xs text-foreground-muted">{t("selectedCount", { count: selected.size })}</span>
                <div className="flex items-center gap-1">
                  <input
                    value={bulkTag}
                    disabled={saving}
                    onChange={(e) => setBulkTag(e.target.value)}
                    onKeyDown={(e) => { if (e.key === "Enter" && !e.nativeEvent.isComposing) { e.preventDefault(); applyTag() } }}
                    placeholder={t("addTagPlaceholder")}
                    aria-label={t("addTagPlaceholder")}
                    className="w-40 rounded-md border border-border bg-foreground/[0.03] px-2 py-1 text-sm outline-none focus:border-brand-teal/40"
                  />
                  <button type="button" onClick={applyTag} disabled={saving} className="rounded-md border border-border px-2 py-1 text-xs hover:bg-foreground/[0.04]">
                    {t("addTag")}
                  </button>
                </div>
                <div className="flex items-start gap-1">
                  <SourcePicker
                    value={bulkSource}
                    onChange={setBulkSource}
                    options={sourceOptions}
                    disabledSources={disabledSources}
                    rules={rules}
                    disabled={saving}
                  />
                  <button type="button" onClick={applySource} disabled={saving || !bulkSource} className="rounded-md border border-border px-2 py-1 text-xs hover:bg-foreground/[0.04] disabled:opacity-40">
                    {t("changeDestination")}
                  </button>
                </div>
                <div className="flex items-center gap-1">
                  <AssetKindSelect value={bulkKind} rules={rules} onChange={setBulkKind} disabled={saving} label={false} />
                  <button type="button" onClick={() => applyToSelected({ kind: bulkKind })} disabled={saving} className="rounded-md border border-border px-2 py-1 text-xs hover:bg-foreground/[0.04] disabled:opacity-40">
                    {t("applyKind")}
                  </button>
                </div>
                <div className="flex items-center gap-1">
                  <AssetBackgroundButtons value={bulkBackground} onChange={setBulkBackground} disabled={saving} label={false} />
                  <button type="button" onClick={() => applyToSelected({ background: bulkBackground })} disabled={saving} className="rounded-md border border-border px-2 py-1 text-xs hover:bg-foreground/[0.04] disabled:opacity-40">
                    {t("applyBackground")}
                  </button>
                </div>
              </>
            )}
          </div>
        )}

        <div className="min-h-0 flex-1 overflow-y-auto">
          {rows.length === 0 && skipped.length === 0 && (
            <p className="px-4 py-6 text-sm text-foreground-muted">{t("empty")}</p>
          )}
          <ul>
            {rows.map((row, index) => (
              <TrayItem
                key={row.id}
                row={row}
                issues={issues.get(row.id) ?? {}}
                selected={selected.has(row.id)}
                locked={saving || row.state === "available"}
                saving={saving}
                bg={bg}
                rules={rules}
                sourceOptions={sourceOptions}
                disabledSources={disabledSources}
                onToggleSelect={toggleSelect(index)}
                onChange={(change) => update(row.id, change)}
                onRemove={() => {
                  setRows((prev) => prev.filter((r) => r.id !== row.id))
                  setSelected((prev) => { const next = new Set(prev); next.delete(row.id); return next })
                  anchor.current = null
                }}
                onSaveAgain={() => {
                  if (!hasIssues(issues.get(row.id) ?? {})) save([row])
                }}
                onShowChanges={() => setChangesOf(row.id)}
              />
            ))}
          </ul>
          {overflow > 0 && (
            <p className="px-4 py-3 text-sm text-amber-500">{t("overflow", { max: rules.maxFilesPerImport, count: overflow })}</p>
          )}
          {skipped.length > 0 && (
            <section className="px-4 py-3">
              <h3 className="mb-1.5 text-xs font-semibold text-foreground-muted">{t("skippedHeading")}</h3>
              <ul className="flex flex-col gap-1">
                {skipped.map((file, i) => (
                  <li key={`${file.path}-${i}`} className="flex flex-wrap gap-x-2 text-xs">
                    <span className="break-all text-foreground-secondary">{file.path}</span>
                    <span className="text-red-400">{tAll(rejectKey(file.reason))}</span>
                  </li>
                ))}
              </ul>
            </section>
          )}
        </div>

        <div className="flex items-center justify-between gap-3 border-t border-border px-4 py-3">
          <span className="text-xs text-foreground-muted">
            {pending.length > savable.length ? t("fixErrors") : ""}
          </span>
          <div className="flex gap-2">
            <button
              type="button"
              onClick={onClose}
              disabled={saving}
              className="rounded-lg border border-border px-3 py-1.5 text-sm hover:bg-foreground/[0.04] disabled:opacity-40"
            >
              {tAll("common.close")}
            </button>
            <button
              type="button"
              onClick={() => save(savable)}
              disabled={saving || savable.length === 0}
              className="flex items-center gap-2 rounded-lg bg-brand-teal/20 px-4 py-1.5 text-sm font-medium text-brand-teal hover:bg-brand-teal/30 disabled:cursor-not-allowed disabled:opacity-40"
            >
              {saving ? t("saving") : t("save", { count: savable.length })}
            </button>
          </div>
        </div>
      </div>

      {changesRow?.asset && (
        <BeforeAfter
          file={changesRow.file}
          asset={changesRow.asset}
          idToken={idToken}
          bg={bg}
          onBgChange={onBgChange}
          onClose={() => setChangesOf(null)}
          onDeleted={() => {
            setChangesOf(null)
            setRows((prev) => prev.filter((r) => r.id !== changesRow.id))
          }}
        />
      )}
    </div>
  )
}
