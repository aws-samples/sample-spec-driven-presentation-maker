// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * A slide thumbnail's chapter colour: a 3 px band down its left edge, the same band the
 * outline's chapters carry. The thumbnail places it (it must be `relative`).
 */

import { CHAPTER_CLASSES, chapterColour } from "./chapters"

export interface ChapterBandProps {
  /** The chapter's position, 1 for the first chapter (`slideChapters`). */
  chapter: number
}

export function ChapterBand({ chapter }: ChapterBandProps) {
  return <span aria-hidden data-surface="chapter-band" className={`absolute inset-y-0 left-0 w-[3px] ${CHAPTER_CLASSES[chapterColour(chapter)].band}`} />
}
