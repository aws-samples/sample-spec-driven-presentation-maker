// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
"use client"

/**
 * Option buttons of the import dialog (kind, background, the preview's light / dark /
 * checker): pressed ones are colour-inverted, the others have no border and no fill.
 */

import { cn } from "@/lib/utils"

export interface ChoiceOption {
  value: string
  label: string
}

export function ChoiceButtons({ options, isPressed, onPress, label, size = "md", tabbable = true, idPrefix }: {
  options: readonly ChoiceOption[]
  isPressed: (value: string) => boolean
  onPress: (value: string) => void
  /** The group's accessible name. */
  label: string
  /** "sm" fits the selection bar. */
  size?: "md" | "sm"
  /** false keeps the buttons out of the Tab order (the detail, where Tab goes name → tags). */
  tabbable?: boolean
  idPrefix?: string
}) {
  return (
    <div role="group" aria-label={label} className={cn("inline-flex flex-wrap items-center", size === "sm" ? "gap-0.5" : "gap-1")}>
      {options.map((option) => {
        const pressed = isPressed(option.value)
        return (
          <button
            key={option.value}
            id={idPrefix ? `${idPrefix}-${option.value}` : undefined}
            type="button"
            aria-pressed={pressed}
            tabIndex={tabbable ? undefined : -1}
            onClick={() => onPress(option.value)}
            className={cn(
              "whitespace-nowrap rounded-full text-sm transition-colors",
              size === "sm" ? "h-8 px-2.5" : "h-[30px] px-3",
              pressed
                ? "bg-foreground text-background"
                : "text-foreground-secondary hover:bg-background-hover hover:text-foreground",
            )}
          >
            {option.label}
          </button>
        )
      })}
    </div>
  )
}
