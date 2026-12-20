// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * StyleCard — one style of the gallery: its cover, its name, its description, and whether the
 * reader made it. Pressing it (or Enter / Space) opens the style's preview.
 *
 * The cover is `StyleSummary.cover` when the outer part had it with the list; otherwise the card
 * asks for it once it is in view (`onVisible`), and shows the name and the description alone
 * until it comes, or when it cannot.
 */

"use client"

import { useEffect, useRef } from "react"
import { useTranslations } from "next-intl"
import type { StyleSummary } from "@/deck-surface/ports"
import { ScaledFrame } from "@/deck-surface/ui/ScaledFrame"

export interface StyleCardProps {
  style: StyleSummary
  /** The cover read for this card, when the summary had none. */
  cover?: string | null
  /** The card's place in the gallery: the cards come in one after another. */
  index: number
  onPick(name: string): void
  /** Called once when a card without a cover comes into view. */
  onVisible?(name: string): void
}

export function StyleCard({ style, cover, index, onPick, onVisible }: StyleCardProps) {
  const t = useTranslations("deckSurface.art")
  const card = useRef<HTMLDivElement>(null)
  const doc = style.cover ?? cover ?? null
  const wants = !doc && !!onVisible
  const asked = useRef(false)
  const visibleRef = useRef(onVisible)
  useEffect(() => { visibleRef.current = onVisible })

  useEffect(() => {
    const el = card.current
    if (!wants || asked.current || !el) return
    const ask = () => {
      if (asked.current) return
      asked.current = true
      visibleRef.current?.(style.name)
    }
    if (typeof IntersectionObserver === "undefined") {
      ask()
      return
    }
    const observer = new IntersectionObserver((entries) => {
      if (entries.some((entry) => entry.isIntersecting)) {
        ask()
        observer.disconnect()
      }
    })
    observer.observe(el)
    return () => observer.disconnect()
  }, [wants, style.name])

  return (
    <div
      ref={card}
      role="button"
      tabIndex={0}
      onClick={() => onPick(style.name)}
      onKeyDown={(e) => {
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault()
          onPick(style.name)
        }
      }}
      aria-label={t("previewStyle", { name: style.name })}
      data-style-card={style.name}
      className="surface-card-in group cursor-pointer overflow-hidden rounded-xl border border-border text-left transition-all duration-300 hover:-translate-y-[2px] hover:border-border-hover focus:outline-none focus:ring-2 focus:ring-ring motion-reduce:hover:translate-y-0"
      style={{ animationDelay: `${index * 60}ms` }}
    >
      <div className="relative overflow-hidden bg-muted">
        {doc ? (
          <ScaledFrame srcDoc={doc} title={style.name} />
        ) : (
          <div className="flex aspect-video items-center justify-center text-xs text-foreground-muted">{t("noPreview")}</div>
        )}
        <div className="absolute inset-0 transition-colors duration-300 group-hover:bg-foreground/5" />
      </div>
      <div className="border-t border-border px-3 py-2.5">
        <div className="flex items-center gap-1.5">
          <p className="truncate text-sm font-medium text-foreground">{style.name}</p>
          {style.source === "user" && (
            <span className="flex-none rounded-full bg-muted px-1.5 py-0.5 text-[11px] font-medium text-foreground-secondary">{t("custom")}</span>
          )}
        </div>
        {style.description && <p className="mt-0.5 line-clamp-1 text-xs text-foreground-muted">{style.description}</p>}
      </div>
    </div>
  )
}
