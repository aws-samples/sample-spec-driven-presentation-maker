// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
"use client"

/**
 * One file in the import dialog's grid: the thumbnail on the canvas of its background, the
 * check that selects it, the name (middle ellipsis) and, only for values that are set, one
 * quiet line of kind · background · tags. A byte-identical copy says so under the name.
 */

import { memo, type KeyboardEvent, type MouseEvent } from "react"
import { useTranslations } from "next-intl"
import { Check } from "lucide-react"
import { cn } from "@/lib/utils"
import { midTruncate } from "@/lib/assets/midTruncate"
import { backgroundProps } from "@/components/assets/BackgroundToggle"
import type { ImportRow } from "@/components/assets/importRow"

export const TrayTile = memo(function TrayTile({ row, selected, selecting, sameAs, meta, onClick, onCheck }: {
  row: ImportRow
  selected: boolean
  /** Something is selected: every check shows. */
  selecting: boolean
  /** The display name of the earlier file with the same bytes. */
  sameAs?: string
  /** Kind · background · tags, only what is set ("" for none). */
  meta: string
  onClick: (id: string, shift: boolean) => void
  onCheck: (id: string, shift: boolean) => void
}) {
  const t = useTranslations("assetAdd.grid")
  const paint = backgroundProps(row.background === "dark" ? "dark" : "light")
  const onKeyDown = (e: KeyboardEvent<HTMLDivElement>) => {
    if (e.target !== e.currentTarget) return
    if (e.key === "Enter" || e.key === " ") {
      e.preventDefault()
      onClick(row.id, e.shiftKey)
    }
  }
  return (
    <div
      role="button"
      tabIndex={0}
      data-tile={row.id}
      aria-pressed={selecting ? selected : undefined}
      title={row.fileName}
      onClick={(e: MouseEvent) => onClick(row.id, e.shiftKey)}
      onKeyDown={onKeyDown}
      className="group min-w-0 cursor-pointer outline-none animate-in fade-in duration-300"
    >
      <div
        className={cn(
          "relative block aspect-[4/3] overflow-hidden rounded-xl transition-transform duration-150 ease-out",
          "after:pointer-events-none after:absolute after:inset-0 after:rounded-[inherit] after:shadow-[inset_0_0_0_1px_var(--border)]",
          "group-hover:after:shadow-[inset_0_0_0_1px_var(--border-hover)] group-focus-visible:outline group-focus-visible:outline-2 group-focus-visible:outline-offset-2 group-focus-visible:outline-ring",
          selected && "scale-[.92] outline outline-[3px] outline-offset-[3px] outline-foreground",
          paint.className,
        )}
        style={paint.style}
      >
        {row.previewUrl && <img src={row.previewUrl} alt="" draggable={false} className="h-full w-full object-contain" />}
        <button
          type="button"
          tabIndex={-1}
          aria-label={t("selectAria", { name: row.displayName })}
          aria-pressed={selected}
          onClick={(e) => { e.stopPropagation(); onCheck(row.id, e.shiftKey) }}
          className={cn(
            "absolute left-2 top-2 z-[1] flex h-[22px] w-[22px] items-center justify-center rounded-full border-[1.5px] transition-opacity",
            selected
              ? "border-background bg-foreground text-background opacity-100"
              : "border-white bg-black/30 text-transparent shadow-[0_0_0_1px_rgba(0,0,0,.12)] opacity-0 group-hover:opacity-100",
            selecting && "opacity-100",
          )}
        >
          <Check className="h-3 w-3" strokeWidth={3} />
        </button>
      </div>
      <div className={cn("mt-2 truncate text-center text-sm", selected ? "text-foreground" : "text-foreground-secondary")}>
        {midTruncate(row.displayName)}
      </div>
      {meta && <div className="truncate text-center text-xs text-foreground-muted">{meta}</div>}
      {sameAs !== undefined && <div className="truncate text-center text-xs text-foreground-muted">{t("sameContent", { name: sameAs })}</div>}
    </div>
  )
})
