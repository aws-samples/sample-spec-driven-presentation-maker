// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
"use client"

/**
 * Option buttons of the import dialog (kind, background, the preview's light / dark /
 * checker; the detail and the selection bar's panels): pressed ones are colour-inverted, the
 * others have no border and no fill.
 */

import { cn } from "@/lib/utils"

export interface ChoiceOption {
  value: string
  label: string
}

export function ChoiceButtons({ options, isPressed, onPress, label, tabbable = true, idPrefix }: {
  options: readonly ChoiceOption[]
  isPressed: (value: string) => boolean
  onPress: (value: string) => void
  /** The group's accessible name. */
  label: string
  /** false keeps the buttons out of the Tab order (the detail, where Tab goes name → tags). */
  tabbable?: boolean
  idPrefix?: string
}) {
  return (
    <div role="group" aria-label={label} className="inline-flex flex-wrap items-center gap-1">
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
              "h-[30px] whitespace-nowrap rounded-full px-3 text-sm transition-colors",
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
