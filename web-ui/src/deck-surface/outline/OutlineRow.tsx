// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * One slide in the outline's list: its number and claim (15 px) in the button that selects
 * it, marks for "changed" and "needs a look", the grip to drag it by and a delete button.
 * Double-click (or Enter, through the panel) edits the claim in place. Below 800 px of the
 * panel the selected row opens the slide's detail under it (`detail`).
 */

"use client"

import { useId, type ReactNode } from "react"
import { CircleAlert, CircleX, GripVertical, TriangleAlert, Trash2 } from "lucide-react"
import { useTranslations } from "next-intl"
import { usePointerDrag, type DragPoint } from "@/deck-surface/ui/pointerDrag"
import { EditableField, type FieldDone } from "./EditableField"
import type { SlideNode } from "./outlineDocument"
import { useOutline } from "./store"

export interface RowDragHandlers {
  onStart(id: string): void
  onMove(point: DragPoint): void
  onEnd(): void
  onCancel(): void
}

export interface OutlineRowProps {
  slide: SlideNode
  sectionId: string
  /** 1 for the first slide of the deck. */
  number: number
  selected: boolean
  changed: boolean
  hasProblems: boolean
  /** How many things check_specs says about this slide. */
  findings?: number
  /** The worst level among them: an error is marked as one. */
  findingLevel?: "error" | "warning"
  editing: boolean
  /** This row is the one being dragged. */
  dragged: boolean
  /** Where the drop line is drawn on this row, if it is. */
  dropLine: "before" | "after" | null
  /** The detail opened under the row (drawn only below 800 px of the panel). */
  detail: ReactNode
  drag: RowDragHandlers
  onSelect(): void
  onEdit(): void
  onEditDone(how: FieldDone): void
  onDelete(): void
}

export function OutlineRow({
  slide, sectionId, number, selected, changed, hasProblems, findings = 0, findingLevel = "warning", editing, dragged, dropLine, detail, drag, onSelect, onEdit, onEditDone, onDelete,
}: OutlineRowProps) {
  const t = useTranslations("deckSurface.outline")
  const outline = useOutline()
  const canEdit = !!outline?.canEdit
  const grip = usePointerDrag({
    onStart: () => drag.onStart(slide.id),
    onMove: (point) => drag.onMove(point),
    onEnd: () => drag.onEnd(),
    onCancel: () => drag.onCancel(),
  })
  const title = slide.message || slide.slug
  const markId = useId()
  const described = [changed && `${markId}-changed`, hasProblems && `${markId}-problems`, findings > 0 && `${markId}-findings`].filter(Boolean).join(" ") || undefined

  const claim = (
    <span className={`outline-claim min-w-0 flex-1 text-[15px] leading-normal ${slide.message ? "text-foreground" : "text-foreground-muted"}`}>
      {slide.message || t("claimPlaceholder")}
    </span>
  )
  const numberMark = <span className="w-6 flex-none font-mono text-xs text-foreground-muted">{number}</span>

  return (
    <li
      data-flip
      data-surface="outline-row"
      data-slug={slide.slug}
      data-slide-id={slide.id}
      data-drop="slide"
      data-section-id={sectionId}
      className={`relative ${dragged ? "opacity-40" : ""}`}
    >
      {dropLine && (
        <span
          aria-hidden
          data-drop-line={dropLine}
          className={`pointer-events-none absolute left-2 right-2 z-10 h-0.5 rounded-full bg-human ${dropLine === "before" ? "-top-px" : "-bottom-px"}`}
        />
      )}
      <div className={`group/row relative flex items-baseline gap-1 rounded-lg px-2 py-1.5 transition-colors ${selected ? "bg-here-soft" : "hover:bg-background-raised"}`}>
        {selected && <span aria-hidden className="absolute bottom-2 left-0 top-2 w-0.5 rounded-full bg-here" />}
        {changed && <span aria-hidden data-changed className="absolute -left-2.5 top-1/2 h-1.5 w-1.5 -translate-y-1/2 rounded-full bg-human" />}
        {editing && canEdit ? (
          <div className="flex min-w-0 flex-1 items-baseline gap-2.5">
            {numberMark}
            <EditableField
              value={slide.message}
              onChange={(value) => outline?.setSlideMessage(slide.id, value)}
              label={t("claimField", { number })}
              name="outline-claim"
              placeholder={t("claimPlaceholder")}
              className="outline-claim text-[15px] leading-normal text-foreground"
              autoFocus
              onDone={onEditDone}
            />
          </div>
        ) : (
          <button
            type="button"
            data-row-button
            aria-current={selected ? "true" : undefined}
            aria-label={t("slideRow", { number, title })}
            aria-describedby={described}
            onClick={onSelect}
            onFocus={onSelect}
            onDoubleClick={canEdit ? onEdit : undefined}
            className="flex min-w-0 flex-1 items-baseline gap-2.5 rounded-md text-left outline-none focus-visible:ring-2 focus-visible:ring-ring"
          >
            {numberMark}
            {claim}
            {changed && <span id={`${markId}-changed`} className="sr-only">{t("changed")}</span>}
            {hasProblems && (
              <span className="flex-none self-center text-danger-text" title={t("hasProblems")}>
                <CircleAlert className="h-3.5 w-3.5" aria-hidden />
                <span id={`${markId}-problems`} className="sr-only">{t("hasProblems")}</span>
              </span>
            )}
            {findings > 0 && (
              <span
                data-surface-check-mark={findingLevel}
                className={`flex-none self-center ${findingLevel === "error" ? "text-danger-text" : "text-warning-text"}`}
                title={t("checkNames", { count: findings })}
              >
                {findingLevel === "error" ? <CircleX className="h-3.5 w-3.5" aria-hidden /> : <TriangleAlert className="h-3.5 w-3.5" aria-hidden />}
                <span id={`${markId}-findings`} className="sr-only">
                  {t("checkMarkDescription", { level: t(findingLevel === "error" ? "checkError" : "checkWarning"), names: t("checkNames", { count: findings }) })}
                </span>
              </span>
            )}
          </button>
        )}
        {canEdit && (
          <span className="flex h-6 flex-none items-center gap-0.5 self-center">
            <button
              type="button"
              onPointerDown={grip.onPointerDown}
              aria-label={t("reorderSlide", { number })}
              title={t("reorderTitle")}
              className={`inline-flex h-6 w-6 touch-none items-center justify-center rounded-md text-foreground-muted opacity-0 transition-opacity hover:bg-background-hover hover:text-foreground focus-visible:opacity-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring group-hover/row:opacity-100 ${selected || grip.dragging ? "opacity-100" : ""} ${grip.dragging ? "cursor-grabbing" : "cursor-grab"}`}
            >
              <GripVertical className="h-3.5 w-3.5" aria-hidden />
            </button>
            <button
              type="button"
              onClick={onDelete}
              aria-label={t("deleteSlide", { number })}
              title={t("deleteSlideTitle")}
              className={`inline-flex h-6 w-6 items-center justify-center rounded-md text-foreground-muted opacity-0 transition-opacity hover:bg-background-hover hover:text-foreground focus-visible:opacity-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring group-hover/row:opacity-100 ${selected ? "opacity-100" : ""}`}
            >
              <Trash2 className="h-3.5 w-3.5" aria-hidden />
            </button>
          </span>
        )}
      </div>
      {selected && detail}
    </li>
  )
}
