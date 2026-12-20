// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * Which slide is selected: the first one, and the one after the selected slide leaves the deck.
 */

import type { SlideStamp } from "@/deck-surface/ports"

/** The slide a deck opens on: the first with a preview, else the first; null without slides. */
export function initialSlide(slides: readonly SlideStamp[]): string | null {
  return (slides.find((slide) => slide.stamp !== null) ?? slides[0])?.slug ?? null
}

/**
 * The selection after a new reading: the same slide while it is there; when it is gone, the
 * slide now at its place (the last one when the deck got shorter); null without slides.
 */
export function keptSlide(prev: readonly SlideStamp[], next: readonly SlideStamp[], selected: string | null): string | null {
  if (selected === null || next.some((slide) => slide.slug === selected)) return selected
  if (next.length === 0) return null
  const at = prev.findIndex((slide) => slide.slug === selected)
  return next[Math.min(Math.max(at, 0), next.length - 1)].slug
}
