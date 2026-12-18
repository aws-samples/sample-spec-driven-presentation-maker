// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
"use client"

/**
 * One import tray row: thumbnail (the original file as `<img>`), name, tags, description,
 * destination, kind and intended background (until saved), its save state and reason. Problems show in red on the field; a rejected row
 * whose code the user can fix offers "Save again".
 */

import type { MouseEvent } from "react"
import { useTranslations } from "next-intl"
import { X } from "lucide-react"
import { RETRYABLE_CODES, rejectKey } from "@/lib/assets/rejectReason"
import type { RulesPayload } from "@/services/assetService"
import { TagEditor } from "@/components/assets/TagEditor"
import { SourcePicker } from "@/components/assets/SourcePicker"
import { AssetKindSelect } from "@/components/assets/AssetKindSelect"
import { AssetBackgroundButtons } from "@/components/assets/AssetBackgroundButtons"
import { backgroundProps, type PreviewBackground } from "@/components/assets/BackgroundToggle"
import { useBlobUrl } from "@/components/assets/useBlobUrl"
import type { RowIssues, TrayRow } from "@/components/assets/trayRow"
import { cn } from "@/lib/utils"

export function TrayItem({
  row, issues, selected, locked, saving, bg, rules, sourceOptions, disabledSources,
  onToggleSelect, onChange, onRemove, onSaveAgain, onShowChanges,
}: {
  row: TrayRow
  issues: RowIssues
  selected: boolean
  /** Editing is locked while a save runs and once the row is stored. */
  locked: boolean
  saving: boolean
  bg: PreviewBackground
  rules: RulesPayload
  sourceOptions: readonly string[]
  disabledSources: ReadonlySet<string>
  onToggleSelect: (event: MouseEvent<HTMLInputElement>) => void
  onChange: (change: Partial<TrayRow>) => void
  onRemove: () => void
  onSaveAgain: () => void
  onShowChanges: () => void
}) {
  const t = useTranslations("assetTray")
  const tAll = useTranslations()
  const thumb = useBlobUrl(row.file)
  const paint = backgroundProps(bg)
  const busy = row.state === "uploading" || row.state === "checking" || (saving && row.state === "queued")
  const retryable = row.state === "rejected" && !!row.code && RETRYABLE_CODES.has(row.code)
  const changed = row.state === "available" && !!row.asset?.sanitized?.visual
  const fieldId = (field: string) => `tray-${row.id}-${field}`

  return (
    <li className={cn("flex gap-3 border-b border-border px-4 py-3", selected && "bg-brand-teal/[0.04]")}>
      <input
        type="checkbox"
        checked={selected}
        onClick={onToggleSelect}
        onChange={() => { /* handled on click, which carries the Shift key */ }}
        disabled={locked}
        aria-label={t("selectRowAria", { name: row.fileName })}
        className="mt-1 h-4 w-4 shrink-0"
      />
      <div className={`flex h-16 w-16 shrink-0 items-center justify-center rounded-md border border-border p-1 ${paint.className}`} style={paint.style}>
        {thumb && <img src={thumb} alt={row.fileName} className="max-h-full max-w-full object-contain" />}
      </div>
      <div className="grid min-w-0 flex-1 grid-cols-1 gap-2 sm:grid-cols-2">
        <div className="flex flex-col gap-1 sm:col-span-2">
          <span className="truncate text-xs text-foreground-muted" title={row.fileName}>{row.fileName}</span>
        </div>
        <div className="flex flex-col gap-1">
          <label htmlFor={fieldId("name")} className="text-xs text-foreground-muted">{t("nameLabel")}</label>
          <input
            id={fieldId("name")}
            value={row.name}
            disabled={locked}
            onChange={(e) => onChange({ name: e.target.value })}
            aria-invalid={!!issues.name}
            className={cn(
              "rounded-md border bg-foreground/[0.03] px-2 py-1 text-sm outline-none disabled:opacity-60",
              issues.name ? "border-red-400/60" : "border-border focus:border-brand-teal/40",
            )}
          />
          {issues.name && <span className="text-xs text-red-400">{tAll(issues.name)}</span>}
          {row.staleRef && <span className="text-xs text-amber-500">{t("staleRef", { stem: row.staleRef })}</span>}
        </div>
        <div className="flex flex-col gap-1">
          <label htmlFor={fieldId("source")} className="text-xs text-foreground-muted">{t("destinationLabel")}</label>
          <SourcePicker
            id={fieldId("source")}
            value={row.source}
            onChange={(source) => onChange({ source })}
            options={sourceOptions}
            disabledSources={disabledSources}
            rules={rules}
            disabled={locked}
            invalid={!!issues.source}
          />
          {issues.source && <span className="text-xs text-red-400">{tAll(issues.source)}</span>}
        </div>
        {row.state !== "available" && (
          <>
            <AssetKindSelect
              id={fieldId("kind")}
              value={row.kind}
              rules={rules}
              onChange={(kind) => onChange({ kind })}
              disabled={locked}
            />
            <AssetBackgroundButtons
              id={fieldId("background")}
              value={row.background}
              onChange={(background) => onChange({ background })}
              disabled={locked}
            />
          </>
        )}
        <div className="flex flex-col gap-1 sm:col-span-2">
          <label htmlFor={fieldId("tags")} className="text-xs text-foreground-muted">{t("tagsLabel")}</label>
          <TagEditor id={fieldId("tags")} tags={row.tags} onChange={(tags) => onChange({ tags })} disabled={locked} invalid={!!issues.tags} />
          {issues.tags && <span className="text-xs text-red-400">{tAll(issues.tags)}</span>}
        </div>
        <div className="flex flex-col gap-1 sm:col-span-2">
          <label htmlFor={fieldId("description")} className="text-xs text-foreground-muted">
            {t("descriptionLabel")} <span className="text-foreground-muted">· {t("descriptionNote")}</span>
          </label>
          <textarea
            id={fieldId("description")}
            value={row.description}
            disabled={locked}
            rows={2}
            onChange={(e) => onChange({ description: e.target.value })}
            placeholder={t("descriptionPlaceholder")}
            aria-invalid={!!issues.description}
            className={cn(
              "resize-none rounded-md border bg-foreground/[0.03] px-2 py-1 text-sm outline-none placeholder:text-foreground-muted disabled:opacity-60",
              issues.description ? "border-red-400/60" : "border-border focus:border-brand-teal/40",
            )}
          />
          {issues.description && <span className="text-xs text-red-400">{tAll(issues.description)}</span>}
        </div>
      </div>
      <div className="flex w-32 shrink-0 flex-col items-end gap-1.5 text-right">
        <button
          type="button"
          onClick={onRemove}
          disabled={saving || busy}
          className="rounded-md p-1 text-foreground-muted hover:text-foreground disabled:opacity-40"
          aria-label={t("removeRowAria", { name: row.fileName })}
        >
          <X className="h-4 w-4" />
        </button>
        {(busy || row.state === "available" || row.state === "rejected") && (
          <span
            data-testid="tray-state"
            className={cn(
              "rounded px-1.5 py-0.5 text-[11px] font-medium",
              row.state === "available" && "bg-brand-teal/15 text-brand-teal",
              row.state === "rejected" && "bg-red-500/15 text-red-400",
              busy && "bg-foreground/[0.06] text-foreground-muted",
            )}
          >
            {t(`states.${row.state}`)}
          </span>
        )}
        {row.state === "rejected" && <span className="text-xs text-red-400">{tAll(rejectKey(row.code))}</span>}
        {changed && (
          <button type="button" onClick={onShowChanges} className="text-xs text-amber-500 underline-offset-2 hover:underline">
            {t("displayChanged")}
          </button>
        )}
        {retryable && !saving && (
          <button
            type="button"
            onClick={onSaveAgain}
            className="rounded-md border border-border px-2 py-1 text-xs hover:bg-foreground/[0.04]"
          >
            {t("saveAgain")}
          </button>
        )}
      </div>
    </li>
  )
}
