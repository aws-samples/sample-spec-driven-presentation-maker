// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
"use client"

/**
 * The one destination of an import: the user's sources with their counts and "New source…",
 * which turns the picker into a name field. The source rule shows under the field only when
 * the typed name breaks it.
 */

import { useEffect, useRef, useState } from "react"
import { useTranslations } from "next-intl"
import { Check, ChevronDown, Plus, X } from "lucide-react"
import { cn } from "@/lib/utils"
import type { RulesPayload, SourceRow } from "@/services/assetService"
import { newSourceIssue } from "@/components/assets/importRow"

export function DestinationPicker({ destination, isNew, newSource, sources, allSources, rules, disabledTarget, disabled = false, onChoose }: {
  destination: string
  isNew: boolean
  /** A source named in this dialog, listed after the user's sources. */
  newSource: string | null
  /** The user's sources that can take new assets. */
  sources: readonly SourceRow[]
  /** Every source name (a new source cannot take one of them). */
  allSources: readonly string[]
  rules: RulesPayload
  /** The destination is a turned-off source. */
  disabledTarget: boolean
  /** Saving: the destination is fixed and the picker cannot open. */
  disabled?: boolean
  onChoose: (name: string) => void
}) {
  const t = useTranslations("assetAdd.destination")
  const [open, setOpen] = useState(false)
  const [naming, setNaming] = useState<string | null>(null)
  const wrap = useRef<HTMLDivElement | null>(null)
  const picker = useRef<HTMLButtonElement | null>(null)
  const issue = naming === null ? null : newSourceIssue(naming, rules, allSources)
  const valid = !!naming && issue === null

  useEffect(() => {
    if (!open) return
    const onDown = (e: MouseEvent) => {
      if (!wrap.current?.contains(e.target as Node)) setOpen(false)
    }
    document.addEventListener("mousedown", onDown)
    return () => document.removeEventListener("mousedown", onDown)
  }, [open])

  const backToPicker = () => {
    setNaming(null)
    requestAnimationFrame(() => picker.current?.focus())
  }
  const create = () => {
    if (!valid || naming === null) return
    onChoose(naming)
    backToPicker()
  }
  const choose = (name: string) => {
    onChoose(name)
    setOpen(false)
    picker.current?.focus()
  }
  const ruleText = issue === "pattern" ? t("rulePattern")
    : issue === "reserved" ? t("ruleReserved", { name: naming ?? "" })
      : issue === "taken" ? t("ruleTaken", { name: naming ?? "" }) : ""

  const option = (name: string, count?: number) => {
    const selected = name === destination
    const fresh = count === undefined
    return (
      <button
        key={name}
        type="button"
        role="option"
        aria-selected={selected}
        onClick={() => choose(name)}
        className={cn(
          "flex w-full items-center gap-2 rounded-full px-2.5 py-[7px] text-left text-sm",
          selected ? "bg-foreground text-background" : "hover:bg-background-hover",
        )}
      >
        <span className="inline-flex w-3.5">{selected && <Check className="h-3.5 w-3.5" strokeWidth={2.2} />}</span>
        <span className="flex-1">
          {fresh && <span className={selected ? "opacity-70" : "text-foreground-muted"}>{t("newLabel")} </span>}
          {name}
        </span>
        {count !== undefined && (
          <span className={cn("text-xs", selected ? "opacity-70" : "text-foreground-muted")}>{t("count", { count })}</span>
        )}
      </button>
    )
  }

  return (
    <div ref={wrap} className={cn("relative flex flex-col", naming !== null && "pb-5")}>
      <div className="flex items-center gap-2">
        <span className="text-sm text-foreground-muted">{t("label")}</span>
        {naming !== null && !disabled ? (
          <div className="relative flex items-center gap-1.5">
            <input
              autoFocus
              value={naming}
              onChange={(e) => setNaming(e.target.value)}
              onKeyDown={(e) => {
                if (e.nativeEvent.isComposing || e.keyCode === 229) return
                if (e.key === "Enter") { e.preventDefault(); create() }
                if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); backToPicker() }
              }}
              placeholder={t("namePlaceholder")}
              aria-label={t("namePlaceholder")}
              aria-describedby="new-source-rule"
              autoComplete="off"
              spellCheck={false}
              maxLength={64}
              className="h-8 w-[220px] rounded-full border border-input bg-transparent px-3 text-sm outline-none focus:border-ring"
            />
            <button
              type="button"
              disabled={!valid}
              onClick={create}
              className="inline-flex h-8 items-center rounded-full border border-border-hover px-3.5 text-sm font-medium hover:bg-background-hover disabled:opacity-35"
            >
              {t("create")}
            </button>
            <button
              type="button"
              onClick={backToPicker}
              aria-label={t("backAria")}
              className="inline-flex h-8 w-8 items-center justify-center rounded-full text-foreground-secondary hover:bg-background-hover hover:text-foreground"
            >
              <X className="h-4 w-4" />
            </button>
            <p id="new-source-rule" aria-live="polite" className="absolute left-3 top-[calc(100%+4px)] whitespace-nowrap text-xs text-foreground-muted">
              {ruleText}
            </p>
          </div>
        ) : (
          <button
            ref={picker}
            type="button"
            aria-haspopup="listbox"
            aria-expanded={open && !disabled}
            disabled={disabled}
            onClick={() => setOpen((v) => !v)}
            onKeyDown={(e) => { if (e.key === "Escape" && open) { e.stopPropagation(); setOpen(false) } }}
            className={cn("inline-flex h-8 items-center gap-1.5 rounded-full px-2.5 text-sm font-medium hover:bg-background-hover", open && !disabled && "bg-background-hover", "disabled:pointer-events-none disabled:opacity-60")}
          >
            {isNew && <span className="font-normal text-foreground-muted">{t("newLabel")}</span>}
            {destination}
            <ChevronDown className="h-3.5 w-3.5 text-foreground-muted" />
          </button>
        )}
      </div>
      {disabledTarget && (naming === null || disabled) && <p className="mt-1 text-xs text-foreground-muted">{t("disabledTarget")}</p>}
      {open && naming === null && !disabled && (
        <div
          role="listbox"
          aria-label={t("listAria")}
          onKeyDown={(e) => { if (e.key === "Escape") { e.stopPropagation(); setOpen(false); picker.current?.focus() } }}
          className="absolute left-11 top-[calc(100%+6px)] z-40 grid min-w-[240px] gap-0.5 rounded-2xl border border-border bg-popover p-1.5 text-popover-foreground shadow-[var(--shadow-float)]"
        >
          {sources.map((s) => option(s.source, s.count))}
          {newSource && !sources.some((s) => s.source === newSource) && option(newSource)}
          <div role="presentation" className="mx-2.5 my-1 h-px bg-border" />
          <button
            type="button"
            role="option"
            aria-selected={false}
            onClick={() => { setOpen(false); setNaming("") }}
            className="flex w-full items-center gap-2 rounded-full px-2.5 py-[7px] text-left text-sm hover:bg-background-hover"
          >
            <span className="inline-flex w-3.5 text-foreground-muted"><Plus className="h-3.5 w-3.5" /></span>
            <span className="flex-1">{t("newSource")}</span>
          </button>
        </div>
      )}
    </div>
  )
}
