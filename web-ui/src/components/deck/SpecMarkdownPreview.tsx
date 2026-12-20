// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * SpecMarkdownPreview — the Outline tab: the deck surface's outline panel (its store sits in
 * SlideCarousel), or the growing tree while there is no outline yet. The brief and the art
 * direction are the deck surface's (`BriefPanel`, `ArtPanel`).
 *
 * @param props.content - specs/outline.md, null while there is none
 */

"use client"

import { OutlinePanel } from "@/deck-surface"
import { OutlineWaiting } from "./SpecWaiting"

export function SpecMarkdownPreview({ content }: { content: string | null }) {
  if (!content) {
    return (
      <div className="flex-1 flex flex-col items-center justify-center text-center px-6 py-20">
        <OutlineWaiting />
      </div>
    )
  }
  return <div className="content-enter flex-1 min-h-0 flex flex-col"><OutlinePanel /></div>
}
