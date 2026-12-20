// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * Gallery — the styles a reader can choose from, as cards: two columns, three when the surface
 * is wide (the root's `data-layout`, whichever way the surface is placed), 16 px apart. While
 * the list is read, six empty boxes stand where the cards will be.
 */

"use client"

import { useTranslations } from "next-intl"
import type { StyleSummary } from "@/deck-surface/ports"
import { Failure } from "./Failure"
import { StyleCard } from "./StyleCard"
import type { Load } from "./useLoad"

export interface GalleryProps {
  styles: Load<StyleSummary[]> | null
  /** Covers read for cards whose summary had none; null for one that could not be read. */
  covers: ReadonlyMap<string, string | null>
  onPick(name: string): void
  /** A card without a cover came into view. */
  onVisible?(name: string): void
  onRetry(): void
}

const GRID = "grid grid-cols-2 gap-4 group-data-[layout=wide]/surface:grid-cols-3"

export function Gallery({ styles, covers, onPick, onVisible, onRetry }: GalleryProps) {
  const t = useTranslations("deckSurface.art")
  if (styles?.kind === "failed") return <Failure what={t("stylesFailed")} reason={styles.message} onRetry={onRetry} />
  if (styles?.kind !== "ready") {
    return (
      <div data-gallery="" role="status" className={GRID}>
        {[0, 1, 2, 3, 4, 5].map((i) => <div key={i} className="aspect-[16/10] animate-pulse rounded-xl bg-foreground/[0.03]" />)}
        <span className="sr-only">{t("stylesLoading")}</span>
      </div>
    )
  }
  return (
    <div data-gallery="" className={GRID}>
      {styles.value.map((style, i) => (
        <StyleCard
          key={style.name}
          style={style}
          cover={covers.get(style.name)}
          index={i}
          onPick={onPick}
          onVisible={covers.has(style.name) ? undefined : onVisible}
        />
      ))}
    </div>
  )
}
