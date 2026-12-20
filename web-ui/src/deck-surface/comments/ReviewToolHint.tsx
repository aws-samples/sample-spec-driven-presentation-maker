// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * ReviewToolHint — pill at the top of the preview while the tool is on, until the first frame (R1.3).
 *
 * `sticky` (default) sits at the top of a scrolling preview; `overlay` lies over the slide's top
 * edge, so the stage keeps its size and a drag aimed at the slide lands on it.
 */

"use client"

import { useTranslations } from "next-intl"

export function ReviewToolHint({ variant = "sticky" }: { variant?: "sticky" | "overlay" }) {
  const t = useTranslations("deckSurface.comments")
  const overlay = variant === "overlay"
  return (
    <div className={overlay ? "pointer-events-none absolute inset-x-0 top-2 z-20 flex justify-center px-2" : "pointer-events-none sticky top-0 z-20 -mb-3 flex justify-center"}>
      <div className={`flex items-center gap-3 rounded-full${overlay ? " max-w-full" : ""} bg-human px-3 py-1 text-xs text-human-ink shadow-[var(--shadow-float)]`} role="status">
        {t("hintDrag")}
        <span className="opacity-75" aria-hidden>·</span>
        {t("hintClick")}
        <span className="opacity-75" aria-hidden>·</span>
        {t("hintExit")}
      </div>
    </div>
  )
}
