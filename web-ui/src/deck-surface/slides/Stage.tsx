// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * Stage — the one slide on the Slides tab, and the row above it.
 *
 * The row: "3 / 7", the slide's title, its slug (481 px and wider, and only when the title is
 * not the slug), the speaker view's button (for the HTML deck's player), the comment tool's
 * button and, while the tray's title row is out of view, the count of comments not sent,
 * previous and next. The stage draws what the slide is (`SlideContent`): SVG, an image,
 * a frame, or why there is nothing; while the next one is read, the one before stays, dimmed,
 * under a ring. An HTML deck plays in its player unless the comment tool is on. The comment
 * layer and its "Comment" button lie over the slide.
 *
 * In `fill` the slide is as large as its box allows in both directions; in `content` (an
 * inline view, whose height is its content's) its width decides, at most 1280 px (§6.8).
 */

"use client"

import { useState, type ReactNode, type Ref } from "react"
import { ChevronLeft, ChevronRight, Loader2, NotebookText } from "lucide-react"
import { useTranslations } from "next-intl"
import type { DeckSnapshot, RevealState, SlideContent } from "@/deck-surface/ports"
import { ReviewSlideCta } from "@/deck-surface/comments/ReviewSlideCta"
import { ReviewSlideLayer } from "@/deck-surface/comments/ReviewSlideLayer"
import { ReviewToolButton } from "@/deck-surface/comments/ReviewToolButton"
import { ReviewToolHint } from "@/deck-surface/comments/ReviewToolHint"
import { useReview } from "@/deck-surface/comments/ReviewProvider"
import { FrameSlide } from "./FrameSlide"
import { HtmlDeckFrame, type HtmlDeckFrameHandle } from "./HtmlDeckFrame"
import { SvgSlide } from "./SvgSlide"
import type { SlideTitle } from "./titles"

/** What the stage shows for the selected slide. */
export type StageShow =
  | { kind: "content"; key: string; content: SlideContent; draw: boolean }
  | { kind: "loading"; previous: { key: string; content: SlideContent } | null }
  | { kind: "failed"; message: string; retry(): void }
  | { kind: "none"; reason: Extract<SlideContent, { kind: "none" }>["reason"] }
  | { kind: "empty" }

export interface StagePlayer {
  slide: { index: number; seq: number } | undefined
  onState(state: RevealState): void
  onNotes(text: string): void
  /** Present when the speaker view can open. */
  onSpeaker?(): void
}

interface StageProps {
  snapshot: DeckSnapshot
  slug: string | null
  index: number
  title: SlideTitle | null
  show: StageShow
  /** The HTML deck's player, when it is on the stage. */
  player: StagePlayer | null
  playerRef: Ref<HtmlDeckFrameHandle>
  reducedMotion: boolean
  onDrawing(drawing: boolean): void
  onBlanked(count: number): void
  /** HTML blocks running over the slide. */
  blocks: ReactNode
  onPrev(): void
  onNext(): void
  /** The comments not sent, shown beside the comment button; pressing it opens the tray. */
  countButton?: { count: number; onShow(): void } | null
  placement?: "fill" | "content"
}

export function Stage({ snapshot, slug, index, title, show, player, playerRef, reducedMotion, onDrawing, onBlanked, blocks, onPrev, onNext, countButton, placement = "fill" }: StageProps) {
  const t = useTranslations("deckSurface.slides")
  const tComments = useTranslations("deckSurface.comments")
  const review = useReview()
  const [hover, setHover] = useState(false)
  const total = snapshot.slides.length
  const size = snapshot.slideShape ?? snapshot.slideSize
  const reviewOn = !!review?.enabled && review.slugs.length > 0
  const toolOn = reviewOn && !!review?.toolOn
  const label = title?.title ?? slug ?? ""

  const picture = (content: SlideContent, draw: boolean) => {
    if (content.kind === "svg") {
      return <SvgSlide content={content} draw={draw} reducedMotion={reducedMotion} onDrawing={onDrawing} onBlanked={onBlanked} />
    }
    if (content.kind === "image") return <img src={content.src} alt="" className="absolute inset-0 h-full w-full object-contain" />
    if (content.kind === "frame") return <FrameSlide src={content.src} title={label} size={size} />
    return <Reason text={t(REASON[content.reason])} />
  }

  let body: ReactNode
  if (player) {
    body = (
      <HtmlDeckFrame
        ref={playerRef}
        src={snapshot.htmlDeck!.playerSrc}
        build={snapshot.htmlDeck!.build}
        title={snapshot.title ?? undefined}
        slide={player.slide}
        onState={player.onState}
        onNotes={player.onNotes}
        onSpeaker={player.onSpeaker}
      />
    )
  } else if (show.kind === "content") {
    body = (
      <div key={show.key} className="absolute inset-0">
        <div className="absolute inset-0" role="img" aria-label={label}>{picture(show.content, show.draw)}</div>
        {blocks}
      </div>
    )
  } else if (show.kind === "loading") {
    body = (
      <>
        {show.previous && <div key={show.previous.key} className="absolute inset-0 opacity-50">{picture(show.previous.content, false)}</div>}
        <div className="absolute inset-0 flex items-center justify-center" role="status">
          <Loader2 className="h-6 w-6 animate-spin text-foreground-muted" aria-hidden="true" />
          <span className="sr-only">{t("loading")}</span>
        </div>
      </>
    )
  } else if (show.kind === "failed") {
    body = (
      <Reason text={t("loadFailed")}>
        <span className="text-xs text-foreground-muted">{show.message}</span>
        <button type="button" onClick={show.retry} className="rounded-md border border-border-hover px-3 py-1 text-sm text-foreground hover:bg-background-hover">
          {t("retry")}
        </button>
      </Reason>
    )
  } else if (show.kind === "none") {
    body = <Reason text={t(REASON[show.reason])} />
  }

  return (
    <>
      <div className={STAGE_ROW}>
        {slug !== null && <span className="flex-none text-xs tabular-nums text-foreground-muted">{t("position", { number: index + 1, total })}</span>}
        {title && <span className="min-w-0 truncate text-sm font-semibold">{title.title}</span>}
        {title && !title.isSlug && <span className="min-w-0 shrink-[4] truncate font-mono text-xs text-foreground-muted @max-[481px]/surface:hidden">{slug}</span>}
        <span className="min-w-0 flex-1" />
        {player?.onSpeaker && (
          <button
            type="button"
            onClick={player.onSpeaker}
            aria-keyshortcuts="S"
            title={t("speakerViewHint")}
            className="inline-flex h-8 flex-none items-center gap-1.5 rounded-lg px-2.5 text-xs text-foreground-muted transition-colors hover:bg-background-hover hover:text-foreground"
          >
            <NotebookText className="h-3.5 w-3.5" />
            {t("speakerView")}
          </button>
        )}
        {reviewOn && <ReviewToolButton on={toolOn} onClick={() => review?.toggleTool()} />}
        {reviewOn && countButton && (
          <button
            type="button"
            onClick={countButton.onShow}
            aria-label={tComments("unsentCount", { count: countButton.count })}
            title={tComments("unsentCount", { count: countButton.count })}
            className="mr-1 inline-flex h-8 flex-none items-center gap-1.5 rounded-lg border border-border-hover px-2.5 text-xs tabular-nums text-foreground hover:bg-background-hover"
          >
            <span className="h-[7px] w-[7px] flex-none rounded-full bg-human" aria-hidden />
            {countButton.count}
          </button>
        )}
        <button type="button" onClick={onPrev} disabled={index <= 0} aria-label={t("previous")} title={t("previous")} className={ARROW}>
          <ChevronLeft className="h-4 w-4" />
        </button>
        <button type="button" onClick={onNext} disabled={index < 0 || index >= total - 1} aria-label={t("next")} title={t("next")} className={ARROW}>
          <ChevronRight className="h-4 w-4" />
        </button>
      </div>
      <div
        className={placement === "content" ? "relative flex flex-none items-center justify-center" : "surface-stage-box relative flex min-h-0 flex-1 items-center justify-center"}
        onMouseEnter={reviewOn && player ? () => setHover(true) : undefined}
        onMouseLeave={reviewOn && player ? () => setHover(false) : undefined}
      >
        <div
          data-surface="stage"
          data-review-slide={reviewOn && slug && !player ? slug : undefined}
          data-hover={hover ? "" : undefined}
          // Outlined only while no slide picture is drawn on it.
          className={`group/slide relative overflow-hidden rounded-lg bg-muted ${player || show.kind === "content" ? "border-0" : "border border-border"} ${toolOn ? "review-tooling" : ""}`}
          // As large as the box allows in both directions (inline: as wide as the panel), at most 1280 px wide.
          style={{
            aspectRatio: `${size.width} / ${size.height}`,
            width: placement === "content" ? "min(100%, 1280px)" : `min(100cqw, calc(100cqh * ${size.width / size.height}), 1280px)`,
          }}
        >
          {body}
          {toolOn && !review?.hintSeen && <ReviewToolHint variant="overlay" />}
          {reviewOn && slug && !player && <ReviewSlideLayer slug={slug} index={index} />}
          {reviewOn && !toolOn && <ReviewSlideCta onClick={() => review?.setToolOn(true)} />}
        </div>
      </div>
    </>
  )
}

/** The row above the slide; the Slides tab's placeholder draws it too. */
export const STAGE_ROW = "flex min-h-7 min-w-0 flex-none items-center gap-2"
export const ARROW = "inline-flex h-8 w-8 flex-none items-center justify-center rounded-lg text-foreground-muted transition-colors hover:bg-background-hover hover:text-foreground disabled:cursor-default disabled:opacity-40 disabled:hover:bg-transparent"

const REASON = { "not-built": "notBuilt", "no-preview": "noPreview", unavailable: "previewUnavailable" } as const

function Reason({ text, children }: { text: string; children?: ReactNode }) {
  return (
    <div className="absolute inset-0 flex flex-col items-center justify-center gap-2 p-4 text-center">
      <span className="text-sm text-foreground-secondary">{text}</span>
      {children}
    </div>
  )
}
