// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * Thumbnails — every slide of the deck, small: a column of 184 px beside the stage when the
 * surface is 1024 px or wider, a strip of 112 px wide slides under it otherwise.
 *
 * Each is a button named "Slide n: title", `aria-current` on the slide on the stage, with its
 * number, its picture, how many comments it has, and a dot for a slide not made yet or made again
 * since it was last on the stage (that one comes in over 0.7 s). Pictures are read only for the
 * thumbnails in view, one at a time (`useSlideContents.queue`); one that cannot be read is an
 * empty box. The current one is kept in view. A slide in a chapter of the outline carries that
 * chapter's colour as a band down the left edge of its picture.
 */

"use client"

import { useEffect, useRef } from "react"
import { useTranslations } from "next-intl"
import type { SlideStamp } from "@/deck-surface/ports"
import { ChapterBand } from "@/deck-surface/outline/ChapterBand"
import { FrameSlide } from "./FrameSlide"
import { SvgSlide } from "./SvgSlide"
import type { SlideTitle } from "./titles"
import type { SlideContents } from "./useSlideContents"

// The class strings the Slides tab's placeholder draws with too (`SlidesPlaceholder`), so the two cannot drift.
export const THUMBS = "flex min-w-0 flex-col gap-1.5"
// The count heads the column beside the stage only. Under the stage the keys' line (← → slide)
// is right above the strip, and the slide count is in the header and the stage's row already.
export const THUMBS_COUNT = "hidden text-xs text-foreground-muted @5xl/surface:block"
export const THUMBS_LIST = "flex gap-1.5 overflow-x-auto p-0.5 @5xl/surface:min-h-0 @5xl/surface:flex-1 @5xl/surface:flex-col @5xl/surface:overflow-x-hidden @5xl/surface:overflow-y-auto"
export const THUMB = "relative block w-28 flex-none overflow-hidden rounded-md border border-border bg-muted text-left transition-colors hover:border-border-hover aria-[current=true]:border-agent-layout aria-[current=true]:ring-1 aria-[current=true]:ring-agent-layout @5xl/surface:w-full"
export const THUMB_LABEL = "flex items-center gap-1.5 px-1.5 py-0.5 text-xs text-foreground-muted"

interface ThumbnailsProps {
  slides: readonly SlideStamp[]
  titles: ReadonlyMap<string, SlideTitle>
  current: string | null
  contents: SlideContents
  /** The stamp each slide was last shown with on the stage. */
  drawn: ReadonlyMap<string, string | null>
  /** Comments not sent yet, by slide. */
  comments: ReadonlyMap<string, number>
  /** Each slide's chapter, 1 for the first (`slideChapters`); a slide before the first chapter has none. */
  chapters: ReadonlyMap<string, number>
  slideSize: { width: number; height: number }
  onPick(slug: string): void
  className?: string
}

export function Thumbnails({ slides, titles, current, contents, drawn, comments, chapters, slideSize, onPick, className }: ThumbnailsProps) {
  const t = useTranslations("deckSurface.slides")
  const list = useRef<HTMLDivElement>(null)
  return (
    <div className={`${THUMBS} ${className ?? ""}`}>
      <p className={THUMBS_COUNT}>{t("count", { count: slides.length })}</p>
      <div ref={list} className={THUMBS_LIST}>
        {slides.map((slide, index) => (
          <Thumb
            key={slide.slug}
            slide={slide}
            number={index + 1}
            title={titles.get(slide.slug)?.title ?? slide.slug}
            current={slide.slug === current}
            contents={contents}
            rebuilt={slide.stamp !== null && drawn.get(slide.slug) !== slide.stamp}
            comments={comments.get(slide.slug) ?? 0}
            chapter={chapters.get(slide.slug)}
            slideSize={slideSize}
            list={list}
            onPick={onPick}
          />
        ))}
      </div>
    </div>
  )
}

interface ThumbProps {
  slide: SlideStamp
  number: number
  title: string
  current: boolean
  contents: SlideContents
  rebuilt: boolean
  comments: number
  chapter: number | undefined
  slideSize: { width: number; height: number }
  list: React.RefObject<HTMLDivElement | null>
  onPick(slug: string): void
}

function Thumb({ slide, number, title, current, contents, rebuilt, comments, chapter, slideSize, list, onPick }: ThumbProps) {
  const t = useTranslations("deckSurface.slides")
  const button = useRef<HTMLButtonElement>(null)
  const { slug, stamp } = slide

  // Read the picture once the thumbnail is in view.
  useEffect(() => {
    const el = button.current
    if (!el || stamp === null) return
    if (typeof IntersectionObserver === "undefined") {
      contents.queue(slug, stamp)
      return
    }
    const observer = new IntersectionObserver(([entry]) => {
      if (entry.isIntersecting) contents.queue(slug, stamp)
      else contents.unqueue(slug, stamp)
    }, { root: list.current })
    observer.observe(el)
    return () => {
      observer.disconnect()
      contents.unqueue(slug, stamp)
    }
  }, [contents, slug, stamp, list])

  useEffect(() => {
    if (current) button.current?.scrollIntoView?.({ block: "nearest", inline: "nearest" })
  }, [current])

  const entry = stamp === null ? undefined : contents.get(slug, stamp)
  const content = entry?.status === "ready" ? entry.content : null
  const notMade = slide.built === false || stamp === null
  return (
    <button
      ref={button}
      type="button"
      aria-current={current || undefined}
      aria-label={t("thumbName", { number, title })}
      data-surface="thumb"
      data-slide={slug}
      onClick={() => onPick(slug)}
      className={THUMB}
    >
      <span
        key={rebuilt ? stamp ?? "" : "shown"}
        className={`relative block overflow-hidden ${rebuilt ? "surface-thumb-enter" : ""}`}
        style={{ aspectRatio: `${slideSize.width} / ${slideSize.height}` }}
      >
        {content?.kind === "svg" && <SvgSlide content={content} />}
        {content?.kind === "image" && <img src={content.src} alt="" className="absolute inset-0 h-full w-full object-contain" />}
        {content?.kind === "frame" && <FrameSlide src={content.src} title={title} size={slideSize} />}
        {chapter !== undefined && <ChapterBand chapter={chapter} />}
      </span>
      <span className={THUMB_LABEL}>
        <span className="tabular-nums">{number}</span>
        <span className="min-w-0 truncate">{title}</span>
      </span>
      {comments > 0 && (
        <span
          className="absolute right-1 top-1 flex h-[18px] min-w-[18px] items-center justify-center rounded-full bg-human px-1 text-[11px] font-semibold text-human-ink"
          aria-label={t("comments", { count: comments })}
          title={t("comments", { count: comments })}
        >
          {comments}
        </span>
      )}
      {(notMade || rebuilt) && (
        <span
          className={`absolute left-1 top-1 h-2 w-2 rounded-full ${notMade ? "bg-foreground-muted" : "bg-agent-content"}`}
          aria-label={t(notMade ? "notBuilt" : "rebuilt")}
          title={t(notMade ? "notBuilt" : "rebuilt")}
          role="img"
        />
      )}
    </button>
  )
}
