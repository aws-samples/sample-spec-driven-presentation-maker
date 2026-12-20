// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * TemplatePicker — the templates above the style, in every state of the Art direction tab.
 *
 * Pressing a template hands its name to the chat (`chooseTemplate`); the agent is the one that
 * confirms a template, by writing deck.json, and the deck read back says which one is in use
 * (a check, a ring and "In use: …"). The reader's own templates come first; the order is not
 * changed when one is confirmed, so a card stays where the reader last saw it.
 *
 * Without the ports to list and choose, only the name of the template in use is shown.
 */

"use client"

import { useEffect, useRef, useState } from "react"
import { Check, Plus } from "lucide-react"
import { useTranslations } from "next-intl"
import type { TemplateSummary } from "@/deck-surface/ports"
import { Failure } from "./Failure"
import type { Load } from "./useLoad"

const PULSE_MS = 600

/** A deck.json template value as its name: "templates/corporate.pptx" is "corporate". */
export function templateName(raw: string | null | undefined): string | null {
  if (!raw) return null
  return raw.replace(/\.pptx$/, "").split("/").pop() || null
}

export interface TemplatePickerProps {
  /** deck.json's template, as written. */
  template: string | null
  /** The list, when templates can be chosen here. */
  templates?: Load<TemplateSummary[]> | null
  onChoose?(name: string): void
  onRetry?(): void
}

export function TemplatePicker({ template, templates, onChoose, onRetry }: TemplatePickerProps) {
  const t = useTranslations("deckSurface.art")
  const current = templateName(template)
  const [pulsing, setPulsing] = useState<string | null>(null)
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null)
  useEffect(() => () => { if (timer.current) clearTimeout(timer.current) }, [])

  const choosing = !!onChoose && templates !== undefined
  if (!choosing && !current) return null

  const choose = (name: string) => {
    onChoose?.(name)
    setPulsing(name)
    if (timer.current) clearTimeout(timer.current)
    timer.current = setTimeout(() => setPulsing(null), PULSE_MS)
  }
  const sorted = templates?.kind === "ready"
    ? [...templates.value].sort((a, b) => (a.source === "user" ? 0 : 1) - (b.source === "user" ? 0 : 1))
    : []

  return (
    <section data-templates="" className="border-b border-border px-6 pb-4 pt-4">
      <div className="mx-auto max-w-4xl">
        <div className="mb-3 flex items-center justify-between gap-3">
          <h3 className="text-xs font-semibold uppercase tracking-wider text-foreground-muted">{t("templateTitle")}</h3>
          {current && (
            <span className="inline-flex items-center gap-1 text-xs text-foreground-secondary">
              <Check className="h-3 w-3" aria-hidden="true" />
              {t("templateInUse", { name: current })}
            </span>
          )}
        </div>
        {!choosing ? null : templates?.kind === "failed" ? (
          <Failure what={t("templatesFailed")} reason={templates.message} onRetry={() => onRetry?.()} />
        ) : templates?.kind !== "ready" ? (
          <div role="status" className="flex gap-3">
            {[0, 1, 2].map((i) => <div key={i} className="h-[68px] w-[180px] shrink-0 animate-pulse rounded-xl bg-foreground/[0.03]" />)}
            <span className="sr-only">{t("templatesLoading")}</span>
          </div>
        ) : (
          <div className="flex gap-3 overflow-x-auto pb-1">
            {sorted.map((item) => {
              const isCurrent = item.name === current
              return (
                <button
                  key={item.name}
                  type="button"
                  onClick={() => choose(item.name)}
                  title={item.description || item.name}
                  aria-label={t("useTemplateNamed", { name: item.name })}
                  data-current={isCurrent || undefined}
                  className={`group relative w-[180px] shrink-0 overflow-hidden rounded-xl border text-left transition-all duration-200 ${
                    isCurrent ? "border-ring bg-muted ring-1 ring-ring/50" : "border-border bg-foreground/[0.02] hover:border-border-hover"
                  } ${item.name === pulsing ? "ring-2 ring-ring/50" : ""}`}
                >
                  <div className={`flex items-center gap-1.5 px-2.5 pt-2 ${item.description ? "pb-0.5" : "pb-2"}`}>
                    {isCurrent && <Check className="h-3 w-3 shrink-0 text-foreground" aria-hidden="true" />}
                    <span className="truncate text-xs font-medium">{item.name}</span>
                    {item.source === "user" && <span className="shrink-0 text-[11px] font-medium text-foreground-muted">{t("custom")}</span>}
                  </div>
                  {item.description && <p className="line-clamp-2 px-2.5 pb-2 text-xs leading-snug text-foreground-muted">{item.description}</p>}
                  {/* What a press does: the template's name goes into the chat. */}
                  <span className="absolute inset-0 flex items-center justify-center gap-1 rounded-xl bg-background/85 text-xs font-medium text-foreground opacity-0 transition-opacity duration-150 group-hover:opacity-100">
                    <Plus className="h-3.5 w-3.5" aria-hidden="true" />
                    {t("useTemplate")}
                  </span>
                </button>
              )
            })}
          </div>
        )}
      </div>
    </section>
  )
}
