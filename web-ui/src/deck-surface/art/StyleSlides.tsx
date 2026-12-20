// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * StyleSlides — the slides of a style, numbered, each in a `ScaledFrame`; for display only.
 *
 * `fill` (the Web UI's page, a view at full size): one column at most 896 px wide and centred,
 * the number in a column of 36 px, 14 px from the slide, 22 px between slides: the panel
 * scrolls, so there is no reason to draw them small. `content` (an inline view): a grid of
 * small ones, whose size the root's `data-layout` sets (220 px and up, 480 px and up when wide).
 * Compact columns are counted from the root's width, which no scrollbar of the tab narrows:
 * the section's 48 px of padding and 12 px gaps give 2 / 3 / 4 columns of 220 px from 500 /
 * 732 / 964 px, auto-fill's count with no scrollbar.
 */

"use client"

import { useTranslations } from "next-intl"
import type { StyleParts } from "@/deck-surface/ports"
import { ScaledFrame } from "@/deck-surface/ui/ScaledFrame"
import { slideDocument } from "./styleDocument"

export interface StyleSlidesProps {
  parts: StyleParts
  /** The style's name, for the frames' titles. */
  name: string
  placement?: "fill" | "content"
}

const LIST = {
  fill: "mx-auto flex w-full max-w-[896px] flex-col gap-[22px]",
  content:
    "grid grid-cols-1 gap-3 group-data-[layout=compact]/surface:@min-[500px]/surface:grid-cols-2 "
    + "group-data-[layout=compact]/surface:@min-[732px]/surface:grid-cols-3 group-data-[layout=compact]/surface:@min-[964px]/surface:grid-cols-4 "
    + "group-data-[layout=wide]/surface:mx-auto group-data-[layout=wide]/surface:max-w-[1120px] "
    + "group-data-[layout=wide]/surface:grid-cols-[repeat(auto-fill,minmax(480px,1fr))] group-data-[layout=wide]/surface:gap-x-4 group-data-[layout=wide]/surface:gap-y-5",
}
const ITEM = {
  fill: "grid grid-cols-[36px_minmax(0,1fr)] gap-x-3.5",
  content: "grid min-w-0 grid-cols-[auto_minmax(0,1fr)] items-start gap-2",
}

export function StyleSlides({ parts, name, placement = "fill" }: StyleSlidesProps) {
  const t = useTranslations("deckSurface.art")
  return (
    <ol data-style-slides={placement} className={LIST[placement]}>
      {parts.slides.map((_, i) => (
        <li key={i} className={ITEM[placement]}>
          <span className={`select-none text-right font-mono text-xs tabular-nums text-foreground-muted ${placement === "fill" ? "pt-2" : "min-w-[2ch]"}`}>{i + 1}</span>
          <div className={`overflow-hidden border border-border-hover ${placement === "fill" ? "rounded-[10px]" : "rounded-lg"}`}>
            <ScaledFrame srcDoc={slideDocument(parts, i)} title={t("slideTitle", { name, number: i + 1 })} />
          </div>
        </li>
      ))}
    </ol>
  )
}
