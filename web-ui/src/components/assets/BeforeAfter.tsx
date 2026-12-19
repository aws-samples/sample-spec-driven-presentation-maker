// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
"use client"

/**
 * An imported SVG before and after its clean-up (design §8.4): the original file's blob URL
 * next to the stored asset's URL, both as `<img>`. "Keep" closes; "Delete" removes the stored
 * asset (`DELETE /assets/items/{source}/{name}`).
 */

import { useState } from "react"
import { useTranslations } from "next-intl"
import { X } from "lucide-react"
import { deleteAsset, AssetApiError, type AssetView } from "@/services/assetService"
import { rejectKey } from "@/lib/assets/rejectReason"
import { BackgroundToggle, backgroundProps, type PreviewBackground } from "@/components/assets/BackgroundToggle"
import { useBlobUrl } from "@/components/assets/useBlobUrl"

export function BeforeAfter({ file, asset, idToken, bg, onBgChange, onClose, onDeleted }: {
  file: Blob
  asset: AssetView
  idToken: string
  bg: PreviewBackground
  onBgChange: (bg: PreviewBackground) => void
  onClose: () => void
  onDeleted: () => void
}) {
  const t = useTranslations("assetTray")
  const tAll = useTranslations()
  const before = useBlobUrl(file)
  const [deleting, setDeleting] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const paint = backgroundProps(bg)

  const remove = async () => {
    setDeleting(true)
    setError(null)
    try {
      await deleteAsset(idToken, asset.source, asset.key)
      onDeleted()
    } catch (e) {
      setError(rejectKey(e instanceof AssetApiError ? e.code : null))
    } finally {
      setDeleting(false)
    }
  }

  return (
    <div className="fixed inset-0 z-[60] flex items-center justify-center bg-black/70 backdrop-blur-sm" onClick={onClose}>
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="before-after-title"
        className="mx-4 w-full max-w-2xl rounded-xl border border-border-hover bg-popover shadow-[var(--shadow-lift)]"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center justify-between gap-3 border-b border-border px-5 py-3">
          <h2 id="before-after-title" className="text-sm font-semibold">{t("beforeAfterTitle")}</h2>
          <div className="flex items-center gap-2">
            <BackgroundToggle value={bg} onChange={onBgChange} />
            <button type="button" onClick={onClose} className="rounded-md p-1 text-foreground-muted hover:text-foreground" aria-label={tAll("common.close")}>
              <X className="h-4 w-4" />
            </button>
          </div>
        </div>
        <div className="grid grid-cols-2 gap-4 px-5 py-4">
          {[{ label: t("before"), src: before }, { label: t("after"), src: asset.url }].map(({ label, src }) => (
            <figure key={label} className="flex flex-col gap-1.5">
              <div className={`flex aspect-square items-center justify-center rounded-lg border border-border p-4 ${paint.className}`} style={paint.style}>
                {src && <img src={src} alt={label} className="max-h-full max-w-full object-contain" />}
              </div>
              <figcaption className="text-xs text-foreground-muted">{label}</figcaption>
            </figure>
          ))}
        </div>
        {error && <p className="px-5 text-xs text-danger-text">{tAll(error)}</p>}
        <div className="flex justify-end gap-2 border-t border-border px-5 py-3">
          <button
            type="button"
            onClick={remove}
            disabled={deleting}
            className="rounded-lg border border-danger/20 bg-danger/15 px-3 py-1.5 text-sm font-medium text-danger-text hover:bg-danger/25 disabled:opacity-50"
          >
            {tAll("common.delete")}
          </button>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg border border-border-hover bg-foreground/10 px-3 py-1.5 text-sm font-medium hover:bg-foreground/[0.14]"
          >
            {t("keep")}
          </button>
        </div>
      </div>
    </div>
  )
}
