// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * A chapter's heading in the outline: its number in the chapter's colour, its title (16 px,
 * editable), how many slides it has, and a delete button that shows on hover and focus. A
 * heading with no title is marked under it (`chapterUntitled`).
 */

"use client"

import { Trash2 } from "lucide-react"
import { useTranslations } from "next-intl"
import { CHAPTER_CLASSES, type ChapterColour } from "./chapters"
import { EditableField } from "./EditableField"
import { ProblemNote } from "./OutlineDetail"
import type { SectionNode } from "./outlineDocument"
import { useOutline } from "./store"

export interface ChapterHeaderProps {
  section: SectionNode
  /** 1 for the first chapter. */
  position: number
  colour: ChapterColour
  slideCount: number
  /** Edit the title as soon as it is drawn (a chapter just added). */
  editTitle: boolean
  onTitleDone(): void
  onDelete(): void
}

export function ChapterHeader({ section, position, colour, slideCount, editTitle, onTitleDone, onDelete }: ChapterHeaderProps) {
  const t = useTranslations("deckSurface.outline")
  const outline = useOutline()
  const canEdit = !!outline?.canEdit
  return (
    <header
      tabIndex={-1}
      data-surface="outline-chapter-header"
      data-section-id={section.id}
      className="group/chapter flex items-baseline gap-2.5 rounded-md px-2 pb-2 outline-none focus-visible:ring-2 focus-visible:ring-ring"
    >
      <span className={`w-6 flex-none font-mono text-xs font-semibold ${CHAPTER_CLASSES[colour].text}`}>{String(position).padStart(2, "0")}</span>
      <div className="min-w-0 flex-1">
        {canEdit ? (
          <EditableField
            value={section.title}
            onChange={(value) => outline?.setSectionTitle(section.id, value)}
            label={t("chapterTitleField", { number: position })}
            name="outline-chapter-title"
            placeholder={t("chapterPlaceholder")}
            className="text-base font-semibold text-foreground"
            autoFocus={editTitle}
            onDone={onTitleDone}
          />
        ) : (
          <h3 className="text-base font-semibold text-foreground">{section.title}</h3>
        )}
        {canEdit && <ProblemNote problems={outline?.problems.get(section.id)} surface="outline-chapter-problems" />}
      </div>
      <span className="flex-none whitespace-nowrap text-xs text-foreground-muted">{t("slideCount", { count: slideCount })}</span>
      {canEdit && (
        <button
          type="button"
          onClick={onDelete}
          aria-label={t("deleteChapter", { number: position })}
          title={t("deleteChapterTitle")}
          className="inline-flex h-6 w-6 flex-none items-center justify-center self-center rounded-md text-foreground-muted opacity-0 transition-opacity hover:bg-background-hover hover:text-foreground focus-visible:opacity-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring group-hover/chapter:opacity-100"
        >
          <Trash2 className="h-3.5 w-3.5" aria-hidden />
        </button>
      )}
    </header>
  )
}
