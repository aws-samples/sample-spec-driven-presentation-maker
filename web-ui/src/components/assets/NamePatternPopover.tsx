// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
"use client"

/**
 * Name the selected files from a pattern (`office-{number}`), in the order of the list, with a
 * live preview. Enter applies, Esc closes.
 */

import { useRef, useState, type KeyboardEvent } from "react"
import { useTranslations } from "next-intl"
import { patternNames } from "@/lib/assets/namePattern"

export function NamePatternPopover({ stems, taken, maxLength, onApply, onClose }: {
  /** The selected files' stems, in screen order. */
  stems: readonly string[]
  /** Names to skip (other files of the import, keys of the destination). */
  taken: ReadonlySet<string>
  /** The display name limit; longer names are cut. */
  maxLength: number
  onApply: (names: string[]) => void
  onClose: () => void
}) {
  const t = useTranslations("assetAdd.pattern")
  const [pattern, setPattern] = useState("")
  const [start, setStart] = useState(1)
  const input = useRef<HTMLInputElement | null>(null)
  const tokens = { numberToken: t("numberToken"), nameToken: t("nameToken") }
  const text = pattern.trim()
  const names = text ? patternNames(text, start, stems, tokens, taken, maxLength) : []
  const shown = names.length > 4 ? [...names.slice(0, 3), "…", names[names.length - 1]] : names

  const apply = () => {
    if (!text || stems.length === 0) return
    onApply(names)
  }
  const insert = (token: string) => {
    const el = input.current
    const from = el?.selectionStart ?? pattern.length
    const to = el?.selectionEnd ?? from
    const next = pattern.slice(0, from) + token + pattern.slice(to)
    setPattern(next)
    requestAnimationFrame(() => {
      el?.focus()
      el?.setSelectionRange(from + token.length, from + token.length)
    })
  }
  const keys = (e: KeyboardEvent) => {
    if (e.nativeEvent.isComposing || e.keyCode === 229) return
    if (e.key === "Enter") { e.preventDefault(); apply() }
    if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); onClose() }
  }
  const field = "h-[34px] rounded-full border border-input bg-transparent px-3 text-sm outline-none focus:border-ring"

  return (
    <div
      role="dialog"
      aria-label={t("aria")}
      className="absolute bottom-[calc(100%+10px)] left-1/2 z-40 grid w-[520px] -translate-x-1/2 gap-3 rounded-2xl border border-border bg-popover p-4 text-popover-foreground shadow-[var(--shadow-float)]"
    >
      <div className="flex items-center gap-2.5">
        <input
          ref={input}
          autoFocus
          value={pattern}
          onChange={(e) => setPattern(e.target.value)}
          onKeyDown={keys}
          placeholder={t("placeholder")}
          aria-label={t("patternAria")}
          autoComplete="off"
          spellCheck={false}
          className={`${field} w-full`}
        />
        <span className="whitespace-nowrap text-sm text-foreground-muted">{t("start")}</span>
        <input
          value={String(start)}
          inputMode="numeric"
          onChange={(e) => setStart(Math.max(0, parseInt(e.target.value, 10) || 0))}
          onKeyDown={keys}
          aria-label={t("startAria")}
          className={`${field} w-[72px] text-center tabular-nums`}
        />
      </div>
      <div className="flex items-center gap-1.5">
        <span className="text-xs text-foreground-muted">{t("insert")}</span>
        {[tokens.numberToken, tokens.nameToken].map((token) => (
          <button
            key={token}
            type="button"
            onMouseDown={(e) => e.preventDefault()}
            onClick={() => insert(token)}
            className="h-[26px] rounded-full border border-dashed border-border-hover px-2.5 text-xs text-foreground-secondary hover:border-solid hover:text-foreground"
          >
            {token}
          </button>
        ))}
      </div>
      <div className="min-h-[21px] truncate whitespace-nowrap text-sm text-foreground-secondary" data-testid="pattern-preview">
        {text ? shown.join("　") : <span className="text-xs text-foreground-muted">{t("empty")}</span>}
      </div>
      <div className="flex items-center justify-between gap-3">
        <span className="text-xs text-foreground-muted">{t("order")}</span>
        <button
          type="button"
          onClick={apply}
          className="inline-flex h-8 items-center rounded-full border border-border-hover px-3.5 text-sm font-medium hover:bg-background-hover"
        >
          {t("apply", { count: stems.length })}
        </button>
      </div>
    </div>
  )
}
