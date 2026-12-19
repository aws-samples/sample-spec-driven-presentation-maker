// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
"use client"

/** One asset in the grid: the file as a lazy `<img>` (never inline SVG) and its name. */

import { useTranslations } from "next-intl"
import type { AssetView } from "@/services/assetService"
import { backgroundProps, type PreviewBackground } from "@/components/assets/BackgroundToggle"
import { cn } from "@/lib/utils"

export function AssetCard({ asset, bg, selected, onSelect, onImageError }: {
  asset: AssetView
  bg: PreviewBackground
  selected: boolean
  onSelect: () => void
  onImageError: () => void
}) {
  const t = useTranslations("assetsPage")
  const paint = backgroundProps(bg)
  return (
    <button
      type="button"
      onClick={onSelect}
      aria-label={t("openDetailAria", { name: asset.label })}
      aria-pressed={selected}
      className={cn(
        "group flex flex-col overflow-hidden rounded-lg border text-left transition-colors",
        selected ? "border-brand-teal/60" : "border-border hover:border-border-hover",
      )}
    >
      <div className={`flex aspect-square items-center justify-center p-3 ${paint.className}`} style={paint.style}>
        <img
          src={asset.url}
          alt={asset.label}
          loading="lazy"
          onError={onImageError}
          className="max-h-full max-w-full object-contain"
        />
      </div>
      <span className="truncate px-2 py-1.5 text-xs text-foreground-secondary" title={asset.label}>{asset.label}</span>
    </button>
  )
}
