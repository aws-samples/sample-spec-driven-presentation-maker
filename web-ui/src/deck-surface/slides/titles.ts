// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * slideTitles — what each slide is called on the stage and on its thumbnail.
 *
 * A slide's title is the claim of its slug in the saved outline (`snapshot.outline`; edits
 * not sent yet do not count). A slug the outline does not name, a claim left empty, or a deck
 * without an outline: the title is the slug itself, and `isSlug` tells the stage not to show
 * the slug a second time.
 */

import { parseOutline } from "@/deck-surface/outline/outlineParser"

export interface SlideTitle { title: string; isSlug: boolean }

export function slideTitles(outline: string | null, slugs: readonly string[]): Map<string, SlideTitle> {
  const claims = new Map<string, string>()
  for (const entry of outline ? parseOutline(outline) : []) {
    if (entry.type === "slide" && entry.message.trim() && !claims.has(entry.slug)) claims.set(entry.slug, entry.message.trim())
  }
  return new Map(slugs.map((slug) => {
    const claim = claims.get(slug)
    return [slug, claim ? { title: claim, isSlug: false } : { title: slug, isSlug: true }]
  }))
}
