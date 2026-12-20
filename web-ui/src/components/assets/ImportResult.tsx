// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
"use client"

/**
 * The one line an import leaves on the Assets page: how many were added where, how many could
 * not be added (red, the only red of the import) with their reasons on request and "Add
 * again" when a reason can be fixed by saving again, and the SVGs that look different after
 * the clean-up with their before / after.
 */

import { useState } from "react"
import { useTranslations } from "next-intl"
import { Check, X } from "lucide-react"
import { RETRYABLE_CODES, rejectKey } from "@/lib/assets/rejectReason"
import { BeforeAfter } from "@/components/assets/BeforeAfter"
import { backgroundProps, type PreviewBackground } from "@/components/assets/BackgroundToggle"
import type { ImportRow } from "@/components/assets/importRow"
import type { ImportResult as Result } from "@/components/assets/useAssetImport"

function Mini({ row }: { row: ImportRow }) {
  const paint = backgroundProps(row.background === "dark" ? "dark" : "light")
  return (
    <span className={`relative block h-[33px] w-11 shrink-0 overflow-hidden rounded-md ${paint.className}`} style={paint.style}>
      {row.previewUrl && <img src={row.previewUrl} alt="" className="h-full w-full object-contain" />}
    </span>
  )
}

export function ImportResult({ result, idToken, onRetry, onDismiss, onDeleted }: {
  result: Result
  idToken: string
  onRetry: () => void
  onDismiss: () => void
  /** A changed asset was deleted from the before / after view. */
  onDeleted: (row: ImportRow) => void
}) {
  const t = useTranslations("assetAdd.result")
  const tAll = useTranslations()
  const [reasons, setReasons] = useState(false)
  const [changes, setChanges] = useState(false)
  const [compare, setCompare] = useState<ImportRow | null>(null)
  const [bg, setBg] = useState<PreviewBackground>("light")
  const failed = result.failed.length
  const retryable = result.failed.some((row) => RETRYABLE_CODES.has(row.code ?? ""))
  const link = "whitespace-nowrap underline underline-offset-[3px]"

  return (
    <div className="mb-6 animate-in fade-in duration-200" role="status" data-testid="import-result">
      <div className="flex min-h-11 flex-wrap items-center gap-2 text-sm">
        <Check className="h-4 w-4 text-foreground-secondary" strokeWidth={2.2} />
        <span>{t("added", { count: result.added.length, source: result.destination })}</span>
        {failed > 0 && (
          <>
            <span className="text-foreground-muted">·</span>
            <span className="text-danger-text">{t("failed", { count: failed })}</span>
            <button type="button" aria-expanded={reasons} onClick={() => setReasons((v) => !v)} className={`${link} text-danger-text decoration-current`}>
              {reasons ? t("hideReasons") : t("showReasons")}
            </button>
          </>
        )}
        {result.changed.length > 0 && (
          <>
            <span className="text-foreground-muted">·</span>
            <span className="text-foreground-secondary">{t("changed", { count: result.changed.length })}</span>
            <button type="button" aria-expanded={changes} onClick={() => setChanges((v) => !v)} className={`${link} text-foreground-secondary decoration-border-hover hover:text-foreground hover:decoration-current`}>
              {t("showChanged")}
            </button>
          </>
        )}
        <button
          type="button"
          onClick={onDismiss}
          aria-label={t("dismiss")}
          className="ml-auto inline-flex h-8 w-8 items-center justify-center rounded-full text-foreground-secondary hover:bg-background-hover hover:text-foreground"
        >
          <X className="h-4 w-4" />
        </button>
      </div>
      {reasons && failed > 0 && (
        <div className="grid gap-2.5 pb-1 pl-6 pt-2">
          {result.failed.map((row) => (
            <div key={row.id} className="flex items-center gap-3">
              <Mini row={row} />
              <div className="min-w-0">
                <div className="truncate text-sm">{row.fileName}</div>
                <div className="text-xs text-foreground-secondary">{tAll(rejectKey(row.code))}</div>
              </div>
            </div>
          ))}
          <div className="flex items-center gap-3">
            <span className="text-xs text-foreground-muted">{t("fixHint")}</span>
            {retryable && (
              <button type="button" onClick={onRetry} className="inline-flex h-8 items-center rounded-full border border-border-hover px-3.5 text-sm font-medium hover:bg-background-hover">
                {t("retry")}
              </button>
            )}
          </div>
        </div>
      )}
      {changes && (
        <div className="grid gap-2.5 pb-1 pl-6 pt-2">
          {result.changed.map((row) => (
            <button key={row.id} type="button" onClick={() => setCompare(row)} className="flex items-center gap-3 text-left hover:text-foreground">
              <Mini row={row} />
              <span className="truncate text-sm text-foreground-secondary">{row.displayName}</span>
            </button>
          ))}
        </div>
      )}
      {compare?.asset && (
        <BeforeAfter
          file={compare.file}
          asset={compare.asset}
          idToken={idToken}
          bg={bg}
          onBgChange={setBg}
          onClose={() => setCompare(null)}
          onDeleted={() => { onDeleted(compare); setCompare(null) }}
        />
      )}
    </div>
  )
}
