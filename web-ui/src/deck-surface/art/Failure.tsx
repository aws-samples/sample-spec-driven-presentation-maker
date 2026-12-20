// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/** What could not be read in the Art direction tab: what, why, and Retry. */

"use client"

import { useTranslations } from "next-intl"

export function Failure({ what, reason, onRetry }: { what: string; reason: string; onRetry(): void }) {
  const t = useTranslations("deckSurface.art")
  return (
    <div role="alert" className="flex flex-col items-center gap-2 px-6 py-10 text-center">
      <p className="text-sm text-foreground">{what}</p>
      {reason && <p className="text-xs text-foreground-muted">{reason}</p>}
      <button type="button" onClick={onRetry} className="rounded-md border border-border-hover px-3 py-1 text-sm text-foreground hover:bg-background-hover">
        {t("retry")}
      </button>
    </div>
  )
}

/** A read on its way. */
export function Reading({ label }: { label: string }) {
  return (
    <div role="status" className="flex items-center justify-center py-20">
      <div className="h-6 w-6 animate-spin rounded-full border-2 border-foreground-muted/30 border-t-foreground-muted" aria-hidden="true" />
      <span className="sr-only">{label}</span>
    </div>
  )
}
