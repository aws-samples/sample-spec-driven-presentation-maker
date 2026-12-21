// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
"use client"

/** The selected source's assets, a page at a time, with "Show more" until all are shown. */

import { useTranslations } from "next-intl"
import type { AssetView } from "@/services/assetService"
import { AssetCard } from "@/components/assets/AssetCard"
import type { PreviewBackground } from "@/components/assets/BackgroundToggle"

export function AssetGrid({ assets, total, bg, selectedRef, loadingMore, onSelect, onMore, onImageError }: {
  assets: AssetView[]
  total: number
  bg: PreviewBackground
  selectedRef: string | null
  loadingMore: boolean
  onSelect: (asset: AssetView) => void
  onMore: () => void
  onImageError: () => void
}) {
  const t = useTranslations("assetsPage")
  const tCommon = useTranslations("common")
  if (assets.length === 0) {
    return <p className="py-10 text-center text-sm text-foreground-muted">{t("emptySource")}</p>
  }
  return (
    <div className="flex flex-col gap-4">
      <div className="grid grid-cols-3 gap-3 sm:grid-cols-4 lg:grid-cols-6">
        {assets.map((asset) => (
          <AssetCard
            key={asset.ref}
            asset={asset}
            bg={bg}
            selected={asset.ref === selectedRef}
            onSelect={() => onSelect(asset)}
            onImageError={onImageError}
          />
        ))}
      </div>
      <div className="flex items-center justify-center gap-3">
        <span className="text-xs text-foreground-muted">{t("shownOf", { shown: assets.length, total })}</span>
        {assets.length < total && (
          <button
            type="button"
            onClick={onMore}
            disabled={loadingMore}
            className="rounded-lg border border-border px-3 py-1.5 text-sm hover:bg-foreground/[0.04] disabled:opacity-50"
          >
            {loadingMore ? tCommon("loading") : t("showMore")}
          </button>
        )}
      </div>
    </div>
  )
}
