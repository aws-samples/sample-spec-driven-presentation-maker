// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
"use client"

/**
 * The import dialog's grid: six columns of files, grouped by folder when some file came from
 * a sub folder (each group with its own "Select all"), then the files that cannot be added
 * (dimmed, not saved) and the tile that adds more files.
 */

import { useTranslations } from "next-intl"
import { Plus } from "lucide-react"
import type { SkippedFile } from "@/lib/assets/collectFiles"
import { midTruncate } from "@/lib/assets/midTruncate"
import type { RulesPayload } from "@/services/assetService"
import { TrayTile } from "@/components/assets/TrayTile"
import type { ImportRow, RowGroup } from "@/components/assets/importRow"

const GRID = "grid grid-cols-6 gap-x-[18px] gap-y-[22px]"

function extOf(path: string): string {
  const name = path.split("/").pop() ?? path
  const dot = name.lastIndexOf(".")
  return dot > 0 ? name.slice(dot + 1).toUpperCase() : name.toUpperCase()
}

export function TrayGrid({
  rows, groups, selection, sameContent, metaOf, skipped, overflow, rules, saving, onTileClick, onCheck, onSelectGroup, onAddFiles,
}: {
  rows: readonly ImportRow[]
  groups: readonly RowGroup[] | null
  selection: ReadonlySet<string>
  /** `id -> display name of the first file with the same bytes`. */
  sameContent: ReadonlyMap<string, string>
  metaOf: (row: ImportRow) => string
  skipped: readonly SkippedFile[]
  overflow: number
  rules: RulesPayload
  saving: boolean
  onTileClick: (id: string, shift: boolean) => void
  onCheck: (id: string, shift: boolean) => void
  /** Add a group's files to the selection, or take them out when all are in. */
  onSelectGroup: (ids: string[]) => void
  onAddFiles: () => void
}) {
  const t = useTranslations("assetAdd.grid")
  const tAdd = useTranslations("assetAdd")
  const selecting = selection.size > 0
  const tile = (row: ImportRow) => (
    <TrayTile
      key={row.id}
      row={row}
      selected={selection.has(row.id)}
      selecting={selecting}
      sameAs={sameContent.get(row.id)}
      meta={metaOf(row)}
      onClick={onTileClick}
      onCheck={onCheck}
    />
  )
  const size = Math.round(rules.maxAssetBytes / (1024 * 1024))
  const end = (
    <>
      {skipped.map((s, i) => {
        const ext = extOf(s.path)
        const name = s.path.split("/").pop() ?? s.path
        return (
          <div key={`${s.path}-${i}`} aria-disabled="true" title={s.path} className="min-w-0 cursor-default animate-in fade-in duration-300">
            <div className="relative flex aspect-[4/3] flex-col items-center justify-center gap-1 overflow-hidden rounded-xl bg-background-panel text-foreground-muted opacity-60">
              <span className="text-xl font-semibold tracking-[.04em]">{ext}</span>
            </div>
            <div className="mt-2 truncate text-center text-sm text-foreground-muted">{midTruncate(name)}</div>
            <div className="truncate text-center text-xs text-foreground-muted">
              {s.reason === "too_large" ? t("tooLarge", { size }) : t("cannotAdd", { ext })}
            </div>
          </div>
        )
      })}
      {!saving && (
        <button type="button" onClick={onAddFiles} className="group block w-full min-w-0 rounded-xl text-center">
          <span className="flex aspect-[4/3] items-center justify-center gap-1.5 rounded-xl border-[1.5px] border-dashed border-border-hover text-sm text-foreground-secondary transition-colors group-hover:border-foreground-muted group-hover:bg-background-hover group-hover:text-foreground">
            <Plus className="h-4 w-4" />
            {t("addTile")}
          </span>
        </button>
      )}
    </>
  )
  const overflowLine = overflow > 0 && (
    <p className="mt-6 text-sm text-foreground-muted">{t("overflow", { max: rules.maxFilesPerImport, count: overflow })}</p>
  )
  if (!groups) {
    return (
      <>
        <div className={GRID} data-testid="tray-grid">{rows.map(tile)}{end}</div>
        {overflowLine}
      </>
    )
  }
  return (
    <div className="grid gap-7" data-testid="tray-grid">
      {groups.map((group) => {
        const ids = group.rows.map((r) => r.id)
        const all = ids.every((id) => selection.has(id))
        const headingId = `group-${group.rows[0].id}`
        return (
          <section key={group.key} aria-labelledby={headingId}>
            <div className="mb-2.5 flex min-h-8 items-center gap-2.5">
              <h2 id={headingId} className="text-sm font-semibold">{group.label ?? t("looseFiles")}</h2>
              <span className="text-xs tabular-nums text-foreground-muted">{t("groupCount", { count: group.rows.length })}</span>
              {!saving && (
                <button
                  type="button"
                  onClick={() => onSelectGroup(ids)}
                  className="inline-flex h-8 items-center rounded-full px-3.5 text-sm font-medium text-foreground-secondary hover:bg-background-hover hover:text-foreground"
                >
                  {all ? tAdd("clearSelection") : tAdd("selectAll")}
                </button>
              )}
            </div>
            <div className={GRID}>{group.rows.map(tile)}</div>
          </section>
        )
      })}
      <div className={GRID}>{end}</div>
      {overflowLine}
    </div>
  )
}
