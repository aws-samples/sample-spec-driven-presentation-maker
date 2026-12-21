// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
"use client"

/**
 * Sources grouped as own, standard (the organisation's, then the built-in ones) and (Local)
 * external, with their counts. Each row has the switch that lets the agent use the source; own
 * sources can be deleted. A source that a higher layer's source of the same name replaces is
 * drawn faint, with a note. A row scrolls horizontally on mobile and stacks on wider screens.
 */

import { useTranslations } from "next-intl"
import { Trash2 } from "lucide-react"
import type { SourceKind, SourceRow } from "@/services/assetService"
import { Switch } from "@/components/ui/switch"
import { cn } from "@/lib/utils"

const GROUPS: { key: "user" | "standard" | "external"; kinds: SourceKind[] }[] = [
  { key: "user", kinds: ["user"] },
  { key: "standard", kinds: ["org", "builtin"] },
  { key: "external", kinds: ["external"] },
]

export function SourceList({ sources, selected, onSelect, onToggle, onDelete, busy }: {
  sources: readonly SourceRow[]
  selected: { kind: SourceKind; source: string } | null
  onSelect: (row: SourceRow) => void
  onToggle: (row: SourceRow, enabled: boolean) => void
  onDelete: (row: SourceRow) => void
  /** Source whose switch is being saved. */
  busy?: string | null
}) {
  const t = useTranslations("assetsPage")
  if (sources.length === 0) return <p className="text-sm text-foreground-muted">{t("noSources")}</p>
  return (
    <nav className="flex gap-4 overflow-x-auto pb-2 md:flex-col md:overflow-visible md:pb-0">
      {GROUPS.map(({ key, kinds }) => {
        const rows = kinds.flatMap((kind) => sources.filter((s) => s.kind === kind))
        if (rows.length === 0) return null
        return (
          <section key={key} className="shrink-0 md:shrink">
            <h2 className="mb-1.5 text-xs font-semibold uppercase tracking-wider text-foreground-muted">{t(`groups.${key}`)}</h2>
            <ul className="flex gap-1 md:flex-col">
              {rows.map((row) => {
                const active = selected?.kind === row.kind && selected.source === row.source
                return (
                  <li
                    key={`${row.kind}/${row.source}`}
                    className={cn(
                      "flex shrink-0 flex-col rounded-lg px-2 py-1.5 md:shrink",
                      active ? "bg-foreground/[0.06]" : "hover:bg-foreground/[0.03]",
                      row.shadowedBy && "opacity-60",
                    )}
                  >
                    <div className="flex items-center gap-2">
                      <button
                        type="button"
                        onClick={() => onSelect(row)}
                        aria-current={active ? "true" : undefined}
                        className="flex min-w-0 flex-1 items-baseline gap-2 text-left"
                      >
                        <span className={cn("truncate text-sm", !row.enabled && "text-foreground-muted")}>{row.source}</span>
                        <span className="shrink-0 text-xs text-foreground-muted">{t("assetCount", { count: row.count })}</span>
                        {!row.enabled && (
                          <span className="shrink-0 rounded bg-foreground/[0.06] px-1 text-[11px] text-foreground-muted">{t("disabledBadge")}</span>
                        )}
                      </button>
                      <Switch
                        checked={row.enabled}
                        disabled={busy === row.source}
                        onCheckedChange={(enabled) => onToggle(row, enabled)}
                        aria-label={t("enableAria", { source: row.source })}
                      />
                      {row.editable && (
                        <button
                          type="button"
                          onClick={() => onDelete(row)}
                          className="rounded-md p-1 text-foreground-muted hover:bg-danger/10 hover:text-danger-text"
                          aria-label={t("deleteSourceAria", { source: row.source })}
                        >
                          <Trash2 className="h-3.5 w-3.5" />
                        </button>
                      )}
                    </div>
                    {row.conflict && <p className="mt-1 max-w-[16rem] text-xs text-warning">{t("conflictNote")}</p>}
                    {row.shadowedBy && <p className="mt-1 max-w-[16rem] text-xs text-foreground-muted">{t("shadowedBy", { kind: row.shadowedBy })}</p>}
                  </li>
                )
              })}
            </ul>
          </section>
        )
      })}
    </nav>
  )
}
