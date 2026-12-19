// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
"use client"

/**
 * The bar that floats at the bottom of the import dialog while files are selected: name them
 * from a pattern, the kind and the background (each opens a small panel with the detail's
 * option buttons: pressed when every selected file has the value, pressing one sets it on all,
 * pressing a pressed one takes it off all), tags, leave them out, clear.
 */

import { useEffect, useRef, type KeyboardEvent } from "react"
import { useTranslations } from "next-intl"
import { X } from "lucide-react"
import { cn } from "@/lib/utils"
import type { FixedField, PoolTag, WordValue } from "@/lib/assets/tagMatch"
import type { RulesPayload } from "@/services/assetService"
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip"
import { toggleBackground } from "@/components/assets/AssetBackgroundButtons"
import { ChoiceButtons, type ChoiceOption } from "@/components/assets/ChoiceButtons"
import { NamePatternPopover } from "@/components/assets/NamePatternPopover"
import { TagField } from "@/components/assets/TagField"
import type { ImportRow } from "@/components/assets/importRow"

export type BarPop = "name" | "kind" | "background" | "tags" | null

const hasSide = (value: string, side: string) => value === side || value === "both"

export function SelectionBar({
  rows, taken, pop, onPop, rules, pool, kindWords, bgWords, onUpdate, onRemove, onClear, onTagAdded,
}: {
  /** The selected files in screen order. */
  rows: readonly ImportRow[]
  /** Names the pattern skips. */
  taken: ReadonlySet<string>
  pop: BarPop
  onPop: (pop: BarPop) => void
  rules: RulesPayload
  pool: ReadonlyMap<string, PoolTag>
  kindWords: readonly WordValue[]
  bgWords: readonly WordValue[]
  onUpdate: (change: (row: ImportRow) => Partial<ImportRow>) => void
  onRemove: () => void
  onClear: () => void
  onTagAdded: (tag: string) => void
}) {
  const t = useTranslations("assetAdd.bar")
  const tTags = useTranslations("assetAdd.tags")
  const tMeta = useTranslations("assetMeta")
  const all = (test: (row: ImportRow) => boolean) => rows.length > 0 && rows.every(test)
  const pressed = (field: FixedField, value: string) =>
    field === "kind" ? all((r) => r.kind === value) : all((r) => hasSide(r.background, value))

  const pressKind = (value: string) => {
    const clear = pressed("kind", value)
    onUpdate(() => ({ kind: clear ? "" : value }))
  }
  const pressSide = (side: string, onlyOn = false) => {
    const off = !onlyOn && pressed("background", side)
    onUpdate((r) => (off || !hasSide(r.background, side)
      ? { background: toggleBackground(r.background, side as "dark" | "light") }
      : {}))
  }
  const bar = useRef<HTMLDivElement | null>(null)
  const triggers = useRef<Partial<Record<Exclude<BarPop, null>, HTMLButtonElement | null>>>({})
  const choicePop = pop === "kind" || pop === "background"
  useEffect(() => {
    if (!choicePop) return
    const onDown = (e: MouseEvent) => {
      if (!bar.current?.contains(e.target as Node)) onPop(null)
    }
    document.addEventListener("mousedown", onDown)
    return () => document.removeEventListener("mousedown", onDown)
  }, [choicePop, onPop])
  const closeChoices = () => {
    const trigger = triggers.current[pop as "kind" | "background"]
    onPop(null)
    trigger?.focus()
  }

  const common = rows.length ? rows[0].ownTags.filter((tag) => rows.every((r) => r.ownTags.includes(tag))) : []
  const sep = <span aria-hidden className="mx-1 h-[18px] w-px bg-border-hover" />
  const popButton = (which: Exclude<BarPop, null>, label: string, extra?: number) => (
    <button
      ref={(el) => { triggers.current[which] = el }}
      type="button"
      aria-pressed={pop === which}
      aria-expanded={pop === which}
      onClick={() => onPop(pop === which ? null : which)}
      className={cn(
        "inline-flex h-8 items-center gap-1.5 rounded-full px-3 text-sm",
        pop === which ? "bg-foreground text-background" : "text-foreground-secondary hover:bg-background-hover hover:text-foreground",
      )}
    >
      {label}
      {extra ? <span className={cn("text-xs", pop === which ? "text-inherit" : "text-foreground")}>{extra}</span> : null}
    </button>
  )

  return (
    <div className="absolute bottom-6 left-1/2 z-30 w-max max-w-[calc(100%-48px)] -translate-x-1/2 animate-in fade-in slide-in-from-bottom-2 duration-150">
      <div
        ref={bar}
        role="toolbar"
        aria-label={t("aria")}
        className="relative flex flex-wrap items-center justify-center gap-x-0.5 gap-y-1 whitespace-nowrap rounded-full border border-border bg-popover p-1.5 text-popover-foreground shadow-[var(--shadow-float)]"
      >
        <span className="pl-3 pr-2.5 text-sm font-medium tabular-nums">{t("selected", { count: rows.length })}</span>
        {sep}
        {popButton("name", t("name"))}
        {popButton("kind", t("kind"))}
        {popButton("background", t("background"))}
        {popButton("tags", t("tags"), common.length)}
        <Tooltip>
          <TooltipTrigger asChild>
            <button
              type="button"
              onClick={onRemove}
              className="inline-flex h-8 items-center rounded-full px-3 text-sm text-foreground-secondary hover:bg-background-hover hover:text-foreground"
            >
              {t("remove")}
            </button>
          </TooltipTrigger>
          <TooltipContent>{t("removeHelp")}</TooltipContent>
        </Tooltip>
        {sep}
        <button
          type="button"
          onClick={onClear}
          aria-label={t("clear")}
          className="inline-flex h-8 w-8 items-center justify-center rounded-full text-foreground-secondary hover:bg-background-hover hover:text-foreground"
        >
          <X className="h-3.5 w-3.5" />
        </button>

        {pop === "name" && (
          <NamePatternPopover
            stems={rows.map((r) => r.stem)}
            taken={taken}
            maxLength={rules.maxDisplayNameLength ?? 200}
            onApply={(names) => {
              const byId = new Map(rows.map((r, i) => [r.id, names[i]]))
              onUpdate((r) => ({ displayName: byId.get(r.id) || r.displayName }))
              onPop(null)
            }}
            onClose={() => onPop(null)}
          />
        )}
        {pop === "kind" && (
          <ChoicePanel
            label={t("kind")}
            options={rules.kinds.map((v) => ({ value: v, label: tMeta.has(`kinds.${v}`) ? tMeta(`kinds.${v}`) : v }))}
            isPressed={(v) => pressed("kind", v)}
            onPress={pressKind}
            onClose={closeChoices}
          />
        )}
        {pop === "background" && (
          <ChoicePanel
            label={t("background")}
            options={(["dark", "light"] as const).map((v) => ({ value: v, label: tMeta(`backgrounds.${v}`) }))}
            isPressed={(v) => pressed("background", v)}
            onPress={(v) => pressSide(v)}
            onClose={closeChoices}
          />
        )}
        {pop === "tags" && (
          <div className="absolute bottom-[calc(100%+10px)] left-1/2 z-40 grid w-[440px] -translate-x-1/2 rounded-2xl border border-border bg-popover p-2 text-popover-foreground shadow-[var(--shadow-float)]">
            <TagField
              id="tray-selection-tags"
              autoFocus
              ariaLabel={tTags("selectionAria")}
              chips={common.map((tag) => ({ tag, auto: false }))}
              placement="panel"
              pool={pool}
              kindWords={kindWords}
              bgWords={bgWords}
              pressed={pressed}
              maxTags={rules.maxTags}
              maxTagLength={rules.maxTagLength}
              onAdd={(tag) => {
                onUpdate((r) => (r.ownTags.includes(tag) || r.ownTags.length >= rules.maxTags
                  ? { droppedAuto: r.droppedAuto.filter((d) => d !== tag) }
                  : { ownTags: [...r.ownTags, tag], droppedAuto: r.droppedAuto.filter((d) => d !== tag) }))
                onTagAdded(tag)
              }}
              onRemove={(chip) => onUpdate((r) => ({ ownTags: r.ownTags.filter((tag) => tag !== chip.tag) }))}
              onFixed={(field, value) => (field === "kind" ? onUpdate(() => ({ kind: value })) : pressSide(value, true))}
              onEscape={() => onPop(null)}
            />
          </div>
        )}
      </div>
    </div>
  )
}

/** The kind or background options above the bar; focus moves into it, Esc closes it. */
function ChoicePanel({ label, options, isPressed, onPress, onClose }: {
  label: string
  options: readonly ChoiceOption[]
  isPressed: (value: string) => boolean
  onPress: (value: string) => void
  onClose: () => void
}) {
  const panel = useRef<HTMLDivElement | null>(null)
  useEffect(() => {
    const buttons = panel.current?.querySelectorAll<HTMLButtonElement>("button")
    const first = buttons ? [...buttons].find((b) => b.getAttribute("aria-pressed") === "true") ?? buttons[0] : null
    first?.focus()
  }, [])
  const keys = (e: KeyboardEvent) => {
    if (e.key !== "Escape") return
    e.preventDefault()
    e.stopPropagation()
    onClose()
  }
  return (
    <div
      ref={panel}
      role="dialog"
      aria-label={label}
      onKeyDown={keys}
      className="absolute bottom-[calc(100%+10px)] left-1/2 z-40 w-max -translate-x-1/2 rounded-2xl border border-border bg-popover p-2 text-popover-foreground shadow-[var(--shadow-float)]"
    >
      <ChoiceButtons label={label} options={options} isPressed={isPressed} onPress={onPress} />
    </div>
  )
}
