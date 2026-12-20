// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * The selected slide's detail: where it is (`n / total`), its slug, previous / next and
 * duplicate; its chapter in the chapter's colour; the claim (16 px); body, visual and
 * evidence; what needs a look; what `check_specs` says about it, when the outer part passes the
 * check; a button for each field it does not have yet.
 *
 * The slug is checked as it is typed: a slug of the wrong shape or a reserved name stays a
 * draft (shown with the reason) and is not written; a slug another slide has is written and
 * marked. Without the ports to edit, everything is shown as text.
 */

"use client"

import { useState } from "react"
import { ChevronDown, ChevronUp, CircleAlert, Copy } from "lucide-react"
import { useTranslations } from "next-intl"
import { CHAPTER_CLASSES, type ChapterColour } from "./chapters"
import { LEVEL } from "./CheckFindings"
import type { LevelledFinding } from "./findings"
import { slugProblems, type Problem } from "./checks"
import { EditableField } from "./EditableField"
import { getSubItemText, SUB_ITEM_KEYS, type OutlineDocument, type SlideNode } from "./outlineDocument"
import type { SubItemKey } from "./outlineParser"
import { useOutline } from "./store"

export interface DetailChapter { title: string; colour: ChapterColour }

export interface OutlineDetailProps {
  /** `side`: the right-hand column (800 px of the panel and wider); `inline`: under the selected row. */
  place: "side" | "inline"
  slide: SlideNode | null
  number: number
  total: number
  chapter: DetailChapter | null
  onPrevious(): void
  onNext(): void
  onDuplicate(): void
  /** What check_specs says about this slide. */
  findings?: LevelledFinding[]
}

type Translate = ReturnType<typeof useTranslations<"deckSurface.outline">>

export function problemText(t: Translate, problem: Problem, slug: string): string {
  switch (problem.kind) {
    case "slugShape": return t("problemSlugShape")
    case "slugReserved": return t("problemSlugReserved", { slug })
    case "slugTwice": return t("problemSlugTwice", { slug })
    case "saysNothing": return t("problemSaysNothing")
    case "subItemEmpty": return t("problemSubItemEmpty", { key: problem.key })
    case "readAsProse": return t("problemReadAsProse", { key: problem.key })
    case "readAsStructure": return t("problemReadAsStructure")
    case "chapterUntitled": return t("problemChapterUntitled")
  }
}

/** The problems of the preamble or a chapter's heading, under it: the mark and the words. */
export function ProblemNote({ problems, surface }: { problems: readonly Problem[] | undefined; surface: string }) {
  const t = useTranslations("deckSurface.outline")
  if (!problems || problems.length === 0) return null
  return (
    <ul data-surface={surface} className="mt-1 space-y-0.5 text-xs text-danger-text">
      {problems.map((problem, index) => (
        <li key={`${problem.kind}-${index}`} className="flex items-center gap-1">
          <CircleAlert className="h-3.5 w-3.5 flex-none" aria-hidden />
          {problemText(t, problem, "")}
        </li>
      ))}
    </ul>
  )
}

const ADD_LABEL = { body: "addBody", visual: "addVisual", evidence: "addEvidence" } as const
const PLACEHOLDER = { body: "bodyPlaceholder", visual: "visualPlaceholder", evidence: "evidencePlaceholder" } as const
const SLUG_KINDS: readonly Problem["kind"][] = ["slugShape", "slugReserved", "slugTwice"]

export function OutlineDetail({ place, slide, number, total, chapter, onPrevious, onNext, onDuplicate, findings }: OutlineDetailProps) {
  const t = useTranslations("deckSurface.outline")
  const outline = useOutline()
  // A slug that is not written yet, for the slide it was typed on.
  const [slugDraft, setSlugDraft] = useState<{ id: string; text: string } | null>(null)
  // Fields opened with "Add …" that have nothing in them yet.
  const [opened, setOpened] = useState<{ id: string; key: SubItemKey } | null>(null)
  const [slugBefore, setSlugBefore] = useState<OutlineDocument | null>(null)

  const frame = place === "side"
    ? "border-l border-border-hover py-1 pl-6 pr-1"
    : "ml-8 mt-1 mb-2 border-l border-border-hover py-1 pl-4 pr-1"

  if (!outline || !slide) {
    return (
      <div data-surface="outline-detail" data-place={place} className={`${frame} text-sm text-foreground-muted`}>
        {t("noSlides")}
      </div>
    )
  }

  const canEdit = outline.canEdit
  const draft = slugDraft?.id === slide.id ? slugDraft.text : null
  const slugCount = (slug: string) => outline.slides.filter((other) => other.id !== slide.id && other.slug === slug).length + 1
  const draftProblems = draft === null ? [] : slugProblems(draft, slugCount(draft))
  const stored = outline.problems.get(slide.id) ?? []
  const problems = draft === null ? stored : [...draftProblems, ...stored.filter((problem) => !SLUG_KINDS.includes(problem.kind))]
  const slugInvalid = problems.some((problem) => SLUG_KINDS.includes(problem.kind))
  const problemsId = `outline-detail-problems-${place}`

  const writeSlug = (text: string) => {
    const found = slugProblems(text, slugCount(text))
    if (found.some((problem) => problem.kind === "slugShape" || problem.kind === "slugReserved")) {
      setSlugDraft({ id: slide.id, text })
      return
    }
    setSlugDraft(null)
    outline.setSlideSlug(slide.id, text)
  }

  const present = (key: SubItemKey) => slide.subItems.some((item) => item.key === key)
  const shownKeys = SUB_ITEM_KEYS.filter((key) => present(key) || (opened?.id === slide.id && opened.key === key))
  const missing = SUB_ITEM_KEYS.filter((key) => !shownKeys.includes(key))

  const iconButton = "inline-flex h-6 w-6 items-center justify-center rounded-md text-foreground-muted transition-colors hover:bg-background-hover hover:text-foreground disabled:pointer-events-none disabled:opacity-35 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"

  return (
    <div data-surface="outline-detail" data-place={place} className={frame}>
      <div className="flex items-center gap-2.5 text-xs text-foreground-muted">
        <span className="flex-none tabular-nums">{t("position", { number, total })}</span>
        {canEdit ? (
          <input
            name="outline-slug"
            aria-label={t("slugField", { number })}
            aria-invalid={slugInvalid || undefined}
            aria-describedby={problems.length > 0 ? problemsId : undefined}
            value={draft ?? slide.slug}
            spellCheck={false}
            className="min-w-0 flex-1 rounded-md bg-transparent px-1 py-0.5 font-mono text-xs text-foreground-secondary outline-none transition-colors hover:bg-background-hover focus:bg-background focus:ring-1 focus:ring-ring aria-invalid:text-danger-text"
            onFocus={() => setSlugBefore(outline.snapshot())}
            onChange={(event) => writeSlug(event.target.value)}
            onBlur={() => {
              if (slugBefore) outline.commit(slugBefore)
              setSlugBefore(null)
            }}
            onKeyDown={(event) => {
              if (event.key === "Escape") {
                event.preventDefault()
                if (slugBefore) outline.restore(slugBefore)
                setSlugBefore(null)
                setSlugDraft(null)
                event.currentTarget.blur()
              } else if (event.key === "Enter") {
                event.preventDefault()
                event.currentTarget.blur()
              }
            }}
          />
        ) : (
          <span className="min-w-0 flex-1 truncate font-mono">{slide.slug}</span>
        )}
        <button type="button" className={iconButton} onClick={onPrevious} disabled={number <= 1} aria-label={t("previousSlide")} title={t("previousSlide")}>
          <ChevronUp className="h-3.5 w-3.5" aria-hidden />
        </button>
        <button type="button" className={iconButton} onClick={onNext} disabled={number >= total} aria-label={t("nextSlide")} title={t("nextSlide")}>
          <ChevronDown className="h-3.5 w-3.5" aria-hidden />
        </button>
        {canEdit && (
          <button type="button" className={iconButton} onClick={onDuplicate} aria-label={t("duplicateSlide", { number })} title={t("duplicate")}>
            <Copy className="h-3.5 w-3.5" aria-hidden />
          </button>
        )}
      </div>

      {chapter && <div className={`mt-3 text-xs ${CHAPTER_CLASSES[chapter.colour].text}`}>{chapter.title}</div>}

      <div className={chapter ? "mt-1" : "mt-3"}>
        {canEdit ? (
          <EditableField
            value={slide.message}
            onChange={(value) => outline.setSlideMessage(slide.id, value)}
            label={t("claimField", { number })}
            name="outline-detail-claim"
            placeholder={t("claimPlaceholder")}
            className="outline-claim text-base font-semibold leading-snug text-foreground"
          />
        ) : (
          <h2 className="outline-claim text-base font-semibold leading-snug text-foreground">{slide.message}</h2>
        )}
      </div>

      {canEdit && problems.length > 0 && (
        <ul id={problemsId} data-surface="outline-problems" className="mt-3 space-y-1 text-xs text-danger-text">
          {problems.map((problem, index) => <li key={`${problem.kind}-${index}`}>{problemText(t, problem, draft ?? slide.slug)}</li>)}
        </ul>
      )}

      {findings && findings.length > 0 && (
        <ul aria-label={t("checkFindings")} data-surface-check-detail="" className="mt-3 space-y-1 text-xs">
          {findings.map((one, index) => {
            const { Icon, text } = LEVEL[one.level]
            return (
              <li key={index} data-level={one.level} className={`flex items-start gap-1 ${text}`}>
                <Icon className="mt-0.5 h-3.5 w-3.5 flex-none" aria-label={t(one.level === "error" ? "checkError" : "checkWarning")} />
                <span className="min-w-0 wrap-break-word">{one.kind}</span>
              </li>
            )
          })}
        </ul>
      )}

      {(shownKeys.length > 0 || (canEdit && missing.length > 0)) && (
        <dl className="mt-4 border-t border-border pt-4">
          {shownKeys.map((key) => (
            <div key={key} className="mt-3.5 first:mt-0">
              <dt className="text-xs text-foreground-muted">{t(key)}</dt>
              <dd className="mt-1 text-sm leading-relaxed text-foreground-secondary">
                {canEdit ? (
                  <EditableField
                    value={getSubItemText(slide, key)}
                    onChange={(value) => outline.setSubItem(slide.id, key, value)}
                    label={t(key)}
                    name={`outline-${key}`}
                    placeholder={t(PLACEHOLDER[key])}
                    multiline
                    autoFocus={opened?.id === slide.id && opened.key === key && !present(key)}
                    onDone={() => setOpened(null)}
                  />
                ) : (
                  <span className="whitespace-pre-wrap">{getSubItemText(slide, key)}</span>
                )}
              </dd>
            </div>
          ))}
          {canEdit && missing.length > 0 && (
            <div className="mt-3.5 flex flex-wrap gap-1.5 first:mt-0">
              {missing.map((key) => (
                <button
                  key={key}
                  type="button"
                  onClick={() => setOpened({ id: slide.id, key })}
                  className="inline-flex h-7 items-center rounded-md border border-dashed border-border-hover px-2.5 text-xs text-foreground-muted transition-colors hover:bg-background-hover hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                >
                  {t(ADD_LABEL[key])}
                </button>
              ))}
            </div>
          )}
        </dl>
      )}
    </div>
  )
}
