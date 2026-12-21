// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * SurfaceTabs — the deck's four steps as a segmented tablist (design §6.11): each tab an icon
 * and its word, a check mark on Brief, Art direction and Outline once the spec is written, the
 * Slides tab's count (`done/total` while some slides have no preview yet, nothing without
 * slides), and a dot on a tab the surface held an automatic switch back from (the reader was
 * editing). Where the header's row cannot hold the words (`data-tab-words="hidden"` on the
 * header, measured by `useHeaderFit`) and at 480 px of the surface and narrower, the word is
 * hidden and still names the tab. Where hiding them is what lets the row hold
 * (`data-tab-marks="hidden"`), the check marks and the count are hidden too; the tab's name
 * still carries them, and the dot stays.
 *
 * ARIA tablist: the focus goes to the current tab only (roving tabindex); ← → Home End move
 * and select. While the deck is loading or could not be read the tabs are drawn but cannot be
 * pressed (`aria-disabled`).
 */

"use client"

import { useRef, type KeyboardEvent } from "react"
import { Check, FileText, Layers, ListTree, Palette, type LucideIcon } from "lucide-react"
import { useTranslations } from "next-intl"
import type { SurfaceTab } from "@/deck-surface/ports"

export const TABS: readonly SurfaceTab[] = ["brief", "artDirection", "outline", "slides"]

const ICONS: Record<SurfaceTab, LucideIcon> = { brief: FileText, artDirection: Palette, outline: ListTree, slides: Layers }

export const tabId = (base: string, tab: SurfaceTab) => `${base}-tab-${tab}`
export const panelId = (base: string, tab: SurfaceTab) => `${base}-panel-${tab}`

interface SurfaceTabsProps {
  /** The prefix of the tabs' and panels' ids. */
  idBase: string
  tab: SurfaceTab | null
  onPick(tab: SurfaceTab): void
  /** Drawn, not pressable (the deck is loading or could not be read). */
  disabled: boolean
  /** Which specs are written. */
  written: Record<"brief" | "artDirection" | "outline", boolean>
  /** Slides with a preview, of all slides. */
  slides: { done: number; total: number }
  /** The tabs with a dot. */
  held: readonly SurfaceTab[]
}

export function SurfaceTabs({ idBase, tab, onPick, disabled, written, slides, held }: SurfaceTabsProps) {
  const t = useTranslations("deckSurface.tabs")
  const buttons = useRef(new Map<SurfaceTab, HTMLButtonElement>())
  const focusable = tab ?? TABS[0]

  const onKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    const at = TABS.indexOf((event.target as HTMLElement).dataset.tab as SurfaceTab)
    if (at < 0) return
    const to = event.key === "ArrowRight" ? (at + 1) % TABS.length
      : event.key === "ArrowLeft" ? (at - 1 + TABS.length) % TABS.length
        : event.key === "Home" ? 0
          : event.key === "End" ? TABS.length - 1 : null
    if (to === null) return
    event.preventDefault()
    buttons.current.get(TABS[to])?.focus()
    if (!disabled) onPick(TABS[to])
  }

  return (
    <div
      role="tablist"
      aria-label={t("label")}
      onKeyDown={onKeyDown}
      className="flex flex-none items-center gap-0.5 rounded-lg bg-muted p-0.5"
    >
      {TABS.map((key) => {
        const Icon = ICONS[key]
        const word = t(key)
        const selected = tab === key
        const dot = held.includes(key)
        const done = key !== "slides" && written[key]
        const count = key === "slides" && slides.total > 0 ? (slides.done < slides.total ? `${slides.done}/${slides.total}` : `${slides.total}`) : null
        let name = dot ? t("held", { name: word }) : done ? t("done", { name: word }) : word
        if (count !== null && slides.done < slides.total) name = t("progress", { name, done: slides.done, total: slides.total })
        else if (count !== null) name = `${name} ${count}`
        return (
          <button
            key={key}
            ref={(element) => { if (element) buttons.current.set(key, element); else buttons.current.delete(key) }}
            type="button"
            role="tab"
            id={tabId(idBase, key)}
            aria-controls={panelId(idBase, key)}
            aria-selected={selected}
            aria-disabled={disabled || undefined}
            aria-label={name}
            title={word}
            tabIndex={key === focusable ? 0 : -1}
            data-surface="tab"
            data-tab={key}
            onClick={() => { if (!disabled) onPick(key) }}
            className={`relative inline-flex min-h-6 min-w-6 items-center justify-center gap-1.5 rounded-md px-2.5 py-1 text-sm motion-safe:transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring @max-[800px]/surface:px-1.5 ${
              selected ? "bg-background font-semibold text-foreground shadow-sm" : "font-medium text-foreground-muted"
            } ${disabled ? "cursor-default" : selected ? "" : "hover:text-foreground"}`}
          >
            <Icon className="h-3.5 w-3.5 flex-none" aria-hidden="true" />
            <span className="whitespace-nowrap group-data-[tab-words=hidden]/header:sr-only @max-[480px]/surface:sr-only">{word}</span>
            {done && <Check className="h-3 w-3 flex-none text-foreground-muted group-data-[tab-marks=hidden]/header:hidden" aria-hidden="true" data-mark="done" />}
            {count !== null && <span className="text-[11px] font-medium tabular-nums text-foreground-muted group-data-[tab-marks=hidden]/header:hidden" aria-hidden="true">{count}</span>}
            {dot && <span className="absolute right-1 top-1 h-1.5 w-1.5 rounded-full bg-here" aria-hidden="true" data-mark="held" />}
          </button>
        )
      })}
    </div>
  )
}
