// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
"use client"

/**
 * Destination source of tray rows: the user's own sources plus "New source…", whose name is
 * checked against `rules.sourceNamePattern` and the reserved names on the spot. Choosing a
 * disabled source shows that its assets stay out of search until it is enabled.
 */

import { useState } from "react"
import { useTranslations } from "next-intl"
import type { RulesPayload } from "@/services/assetService"
import { sourceIssue } from "@/components/assets/trayRow"
import { cn } from "@/lib/utils"

/** Option value of "New source…"; `_` is not allowed in source names, so no source can collide. */
const NEW = "__new_source__"

export function SourcePicker({ value, onChange, options, disabledSources, rules, disabled, invalid, id }: {
  value: string
  onChange: (source: string) => void
  /** Own sources a row can go to (new ones made in the tray included). */
  options: readonly string[]
  disabledSources: ReadonlySet<string>
  rules: RulesPayload
  disabled?: boolean
  invalid?: boolean
  id?: string
}) {
  const t = useTranslations("assetTray")
  const tAll = useTranslations()
  const [creating, setCreating] = useState(false)
  const [draft, setDraft] = useState("")
  const [error, setError] = useState<string | null>(null)
  const choices = value && !options.includes(value) ? [...options, value] : options

  const create = () => {
    const name = draft.trim()
    const issue = sourceIssue(name, rules)
    if (issue) {
      setError(issue)
      return
    }
    setCreating(false)
    setDraft("")
    setError(null)
    onChange(name)
  }

  if (creating) {
    return (
      <div className="flex flex-col gap-1">
        <div className="flex items-center gap-1">
          <input
            id={id}
            autoFocus
            value={draft}
            onChange={(e) => { setDraft(e.target.value); setError(null) }}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.nativeEvent.isComposing) { e.preventDefault(); create() }
              if (e.key === "Escape") { setCreating(false); setError(null) }
            }}
            placeholder={t("newSourcePlaceholder")}
            aria-label={t("newSourceAria")}
            aria-invalid={!!error}
            className={cn(
              "min-w-0 flex-1 rounded-md border bg-foreground/[0.03] px-2 py-1 text-sm outline-none",
              error ? "border-red-400/60" : "border-border focus:border-brand-teal/40",
            )}
          />
          <button type="button" onClick={create} className="rounded-md border border-border px-2 py-1 text-xs hover:bg-foreground/[0.04]">
            {t("createSource")}
          </button>
          <button
            type="button"
            onClick={() => { setCreating(false); setError(null) }}
            className="rounded-md px-2 py-1 text-xs text-foreground-muted hover:text-foreground"
          >
            {tAll("common.cancel")}
          </button>
        </div>
        {error && <span className="text-xs text-red-400">{tAll(error)}</span>}
      </div>
    )
  }

  return (
    <div className="flex flex-col gap-1">
      <select
        id={id}
        value={value}
        disabled={disabled}
        aria-invalid={invalid}
        onChange={(e) => {
          if (e.target.value === NEW) {
            setCreating(true)
            setDraft("")
            return
          }
          onChange(e.target.value)
        }}
        className={cn(
          "rounded-md border bg-foreground/[0.03] px-2 py-1 text-sm outline-none disabled:opacity-50",
          invalid ? "border-red-400/60" : "border-border focus:border-brand-teal/40",
        )}
      >
        {!value && <option value="">{t("chooseDestination")}</option>}
        {choices.map((source) => (
          <option key={source} value={source}>{source}</option>
        ))}
        <option value={NEW}>{t("newSource")}</option>
      </select>
      {value && disabledSources.has(value) && <span className="text-xs text-amber-500">{t("disabledTarget")}</span>}
    </div>
  )
}
