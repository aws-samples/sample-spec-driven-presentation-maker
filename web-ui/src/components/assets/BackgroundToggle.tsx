// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
"use client"

/**
 * Light / dark / checkerboard background behind asset previews (design §8.2). One state per
 * page, never stored: the grid, the detail panel and the import tray all follow it.
 */

import type { CSSProperties } from "react"
import { useTranslations } from "next-intl"
import { cn } from "@/lib/utils"

export type PreviewBackground = "light" | "dark" | "checker"

const BACKGROUNDS: PreviewBackground[] = ["light", "dark", "checker"]

/** Class and style that paint `bg` behind a preview. */
export function backgroundProps(bg: PreviewBackground): { className: string; style?: CSSProperties } {
  if (bg === "light") return { className: "bg-white" }
  if (bg === "dark") return { className: "bg-neutral-900" }
  return {
    className: "bg-white",
    style: {
      backgroundImage: "repeating-conic-gradient(#d4d4d4 0% 25%, #ffffff 0% 50%)",
      backgroundSize: "16px 16px",
    },
  }
}

export function BackgroundToggle({ value, onChange }: { value: PreviewBackground; onChange: (bg: PreviewBackground) => void }) {
  const t = useTranslations("assetsPage")
  return (
    <div role="radiogroup" aria-label={t("background")} className="inline-flex rounded-lg border border-border p-0.5">
      {BACKGROUNDS.map((bg) => (
        <button
          key={bg}
          type="button"
          role="radio"
          aria-checked={value === bg}
          onClick={() => onChange(bg)}
          className={cn(
            "px-2 py-0.5 text-xs rounded-md transition-colors",
            value === bg ? "bg-foreground/10 text-foreground" : "text-foreground-muted hover:text-foreground",
          )}
        >
          {t(`bg.${bg}`)}
        </button>
      ))}
    </div>
  )
}
