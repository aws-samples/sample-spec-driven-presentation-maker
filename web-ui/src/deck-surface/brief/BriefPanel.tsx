// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * BriefPanel — the Brief tab: specs/brief.md as the document it is written as.
 *
 * A band names the file, its number of lines and whether it was approved (the outline exists:
 * the agent writes the outline once the brief is agreed). Under it the document (Markdown.tsx),
 * at most 46rem wide and centred, and, when it has two headings or more, the list of them:
 * beside the text when the surface is 761 px wide or wider, above it when narrower. Pressing a
 * heading scrolls the panel to it. In an inline view (`content`) the band also holds the
 * choice between keeping to the Slides tab's height and showing the whole brief (`fit`).
 *
 * No brief yet: "No brief yet", or, while the agent works, the page being written.
 */

"use client"

import { useMemo, useRef } from "react"
import { FileCheck2, FileClock } from "lucide-react"
import { useTranslations } from "next-intl"
import { Markdown, markdownHeadings } from "@/deck-surface/markdown/Markdown"
import { lexMarkdown } from "@/deck-surface/markdown/tokens"
import { FitToggle, type Fit } from "@/deck-surface/ui/FitToggle"
import { BriefWaiting } from "./BriefWaiting"

export interface BriefPanelProps {
  /** specs/brief.md; null while there is none. */
  brief: string | null
  /** The outline exists: the brief was approved. */
  approved: boolean
  /** The agent is working: a brief that is not there yet is being written. */
  busy: boolean
  openLink?(url: string): void
  /** In an inline view: the brief keeps to the Slides tab's height, or is shown whole. */
  fit?: Fit
}

/** Room between the top of the panel and a heading it scrolls to. */
const JUMP_GAP_PX = 8

export function BriefPanel({ brief, approved, busy, openLink, fit }: BriefPanelProps) {
  const t = useTranslations("deckSurface.brief")
  const states = useTranslations("deckSurface.states")
  const scroller = useRef<HTMLDivElement>(null)
  const article = useRef<HTMLElement>(null)
  const tokens = useMemo(() => (brief === null ? [] : lexMarkdown(brief)), [brief])
  const heads = useMemo(() => markdownHeadings(tokens), [tokens])

  if (brief === null) {
    return (
      <div className="flex flex-1 flex-col items-center justify-center px-6 py-20 text-center">
        {busy ? <BriefWaiting /> : <p className="text-sm text-foreground-muted">{states("noBrief")}</p>}
      </div>
    )
  }

  const jump = (index: number) => {
    const box = scroller.current
    const target = article.current?.querySelectorAll("h2, h3")[index]
    if (!box || !target) return
    box.scrollTop += target.getBoundingClientRect().top - box.getBoundingClientRect().top - JUMP_GAP_PX
  }
  const listed = heads.length >= 2
  const Approval = approved ? FileCheck2 : FileClock

  return (
    <div ref={scroller} data-brief-panel="" className="min-h-0 flex-1 overflow-y-auto px-6 py-6">
      <div className={`mx-auto ${listed ? "max-w-[calc(46rem+208px)]" : "max-w-[46rem]"}`}>
        <div className="mb-4 flex items-center justify-between gap-3 border-b border-border pb-2 text-xs text-foreground-muted">
          <span className="min-w-0 truncate">
            <span className="font-mono">{t("file")}</span>
            <span className="mx-1.5" aria-hidden="true">{"·"}</span>
            <span>{t("lines", { count: brief.split("\n").length })}</span>
          </span>
          <span className="flex flex-none items-center gap-2">
            <span className="inline-flex items-center gap-1.5" title={t(approved ? "approvedHint" : "pendingHint")}>
              <Approval className="h-3.5 w-3.5" aria-hidden="true" />
              {t(approved ? "approved" : "pending")}
            </span>
            {fit && <FitToggle fit={fit} />}
          </span>
        </div>
        <div className="flex flex-col gap-4 @min-[761px]/surface:flex-row @min-[761px]/surface:items-start @min-[761px]/surface:gap-[18px]">
          <article ref={article} data-brief="" data-surface="doc" className="min-w-0 max-w-[46rem] flex-1 wrap-break-word">
            <Markdown tokens={tokens} openLink={openLink} />
          </article>
          {listed && (
            <nav
              aria-label={t("headings")}
              className="order-first border-b border-border pb-2 @min-[761px]/surface:sticky @min-[761px]/surface:top-0 @min-[761px]/surface:order-none @min-[761px]/surface:w-[190px] @min-[761px]/surface:flex-none @min-[761px]/surface:border-b-0 @min-[761px]/surface:border-l @min-[761px]/surface:pb-0 @min-[761px]/surface:pl-2.5"
            >
              <p className="mb-1.5 text-[11px] text-foreground-muted">{t("headings")}</p>
              {heads.map((head, i) => (
                <button
                  key={i}
                  type="button"
                  onClick={() => jump(i)}
                  className={`block w-full py-0.5 text-left leading-snug text-foreground-muted hover:text-foreground ${head.level === 3 ? "pl-2.5 text-[11px]" : "text-xs"}`}
                >
                  {head.text}
                </button>
              ))}
            </nav>
          )}
        </div>
      </div>
    </div>
  )
}
