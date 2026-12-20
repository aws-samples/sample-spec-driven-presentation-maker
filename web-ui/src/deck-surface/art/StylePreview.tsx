// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/** StylePreview — every slide of the style a reader pressed in the gallery, with Select and Back. */

"use client"

import { ArrowLeft, Check } from "lucide-react"
import { useTranslations } from "next-intl"
import type { StyleParts } from "@/deck-surface/ports"
import { Failure, Reading } from "./Failure"
import { StyleSlides } from "./StyleSlides"
import type { Load } from "./useLoad"

export interface StylePreviewProps {
  name: string
  parts: Load<StyleParts> | null
  placement?: "fill" | "content"
  onBack(): void
  onSelect(): void
  onRetry(): void
}

export function StylePreview({ name, parts, placement = "fill", onBack, onSelect, onRetry }: StylePreviewProps) {
  const t = useTranslations("deckSurface.art")
  return (
    <div>
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border px-6 py-3">
        <div className="flex min-w-0 items-center gap-3">
          <button
            type="button"
            onClick={onBack}
            className="inline-flex flex-none items-center gap-1.5 rounded-lg px-2 py-1.5 text-xs text-foreground-muted transition-colors hover:bg-foreground/[0.06] hover:text-foreground"
          >
            <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
            {t("back")}
          </button>
          <h2 className="truncate text-sm font-semibold">{name}</h2>
          <p className="hidden text-xs text-foreground-muted @min-[640px]/surface:block">{t("previewHint")}</p>
        </div>
        <button
          type="button"
          onClick={onSelect}
          className="inline-flex items-center gap-1.5 rounded-lg bg-primary px-3 py-1.5 text-xs font-medium text-primary-foreground transition-colors hover:bg-primary/90"
        >
          <Check className="h-3.5 w-3.5" aria-hidden="true" />
          {t("select")}
        </button>
      </div>
      <div className="p-6">
        {parts?.kind === "failed" ? (
          <Failure what={t("styleFailed")} reason={parts.message} onRetry={onRetry} />
        ) : parts?.kind === "ready" ? (
          <StyleSlides parts={parts.value} name={name} placement={placement} />
        ) : (
          <Reading label={t("styleLoading")} />
        )}
      </div>
    </div>
  )
}
