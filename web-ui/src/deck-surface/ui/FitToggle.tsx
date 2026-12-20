// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * FitToggle — in an inline view (`content`), whether a document tab (the brief, the art
 * direction while the view is not wide) keeps to the height of the Slides tab and scrolls
 * inside it, or is shown whole and makes the view as tall as it (design §6.8). One choice for
 * both tabs, held by the surface's root.
 */

"use client"

import { ChevronsDownUp, ChevronsUpDown } from "lucide-react"
import { useTranslations } from "next-intl"

export interface Fit { whole: boolean; onToggle(): void }

export function FitToggle({ fit }: { fit: Fit }) {
  const t = useTranslations("deckSurface.fit")
  const Icon = fit.whole ? ChevronsDownUp : ChevronsUpDown
  return (
    <button
      type="button"
      onClick={fit.onToggle}
      aria-expanded={fit.whole}
      className="inline-flex h-7 flex-none items-center gap-1.5 rounded-md px-2 text-xs text-foreground-muted transition-colors hover:bg-background-hover hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
    >
      <Icon className="h-3.5 w-3.5" aria-hidden="true" />
      {t(fit.whole ? "fitHeight" : "showAll")}
    </button>
  )
}
