// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
"use client"

/**
 * An asset's intended background as two buttons, dark and light, that toggle on their own:
 * both pressed is "both" (made for either background), neither is "" (not set).
 */

import { useId } from "react"
import { useTranslations } from "next-intl"
import { cn } from "@/lib/utils"

const SIDES = ["dark", "light"] as const
type Side = (typeof SIDES)[number]

/** The value after pressing `side`: "dark" / "light" / "both", or "" when neither is pressed. */
export function toggleBackground(value: string, side: Side): string {
  const pressed = new Set(SIDES.filter((s) => value === s || value === "both"))
  if (pressed.has(side)) pressed.delete(side)
  else pressed.add(side)
  if (pressed.size === 2) return "both"
  return pressed.size === 1 ? [...pressed][0] : ""
}

export function AssetBackgroundButtons({ id, value, onChange, disabled, label = true }: {
  id?: string
  value: string
  onChange: (value: string) => void
  disabled?: boolean
  /** Show the label and help text above the buttons (false: the label goes to `aria-label`). */
  label?: boolean
}) {
  const t = useTranslations("assetMeta")
  const labelId = useId()
  const group = (
    <div
      id={id}
      role="group"
      aria-labelledby={label ? labelId : undefined}
      aria-label={label ? undefined : t("backgroundLabel")}
      className="flex gap-1"
    >
      {SIDES.map((side) => {
        const pressed = value === side || value === "both"
        return (
          <button
            key={side}
            type="button"
            aria-pressed={pressed}
            disabled={disabled}
            onClick={() => onChange(toggleBackground(value, side))}
            className={cn(
              "rounded-md border px-2 py-1 text-sm transition-colors disabled:opacity-60",
              pressed
                ? "border-brand-teal/40 bg-brand-teal/10 text-foreground"
                : "border-border text-foreground-muted hover:bg-foreground/[0.04] hover:text-foreground",
            )}
          >
            {t(`backgrounds.${side}`)}
          </button>
        )
      })}
    </div>
  )
  if (!label) return group
  return (
    <div className="flex flex-col gap-1">
      <span id={labelId} className="text-xs text-foreground-muted">{t("backgroundLabel")}</span>
      {group}
      <span className="text-xs text-foreground-muted">{t("backgroundHelp")}</span>
    </div>
  )
}
