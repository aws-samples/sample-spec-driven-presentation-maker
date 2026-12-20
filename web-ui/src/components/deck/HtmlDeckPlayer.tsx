// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * HtmlDeckPlayer — the deck page's view of an HTML deck (output.html, reveal.js), until the
 * deck surface's Slides tab places the player itself.
 *
 * The deck plays in the surface's `HtmlDeckFrame` (its sandbox and its talk with reveal.js),
 * in a box of the deck's aspect ratio. Below it, the speaker view (button, or `S` while the
 * page has the keys) opens in a window of the Web UI's own (`useSpeakerWindow`).
 */

"use client"

import { useCallback, useRef, type ReactNode } from "react"
import { useTranslations } from "next-intl"
import { NotebookText } from "lucide-react"
import { HtmlDeckFrame, type HtmlDeckFrameHandle } from "@/deck-surface"
import { previewIdentity } from "@/lib/preview"
import { notifyError } from "@/lib/errors"
import { useSpeakerControls, useSpeakerWindow } from "@/components/deck/useSpeakerWindow"

/** A request to show a slide; a new `seq` repeats the jump to the same index. */
export interface HtmlPlayerSlide {
  /** 0-based slide index in the deck. */
  index: number
  seq: number
}

interface HtmlDeckPlayerProps {
  htmlUrl: string
  /** Canvas size in CSS px; sets the player's aspect ratio. */
  slideSize?: { width: number; height: number }
  deckName?: string
  /** Slide to show (thumbnail click, search jump). */
  slide?: HtmlPlayerSlide | null
  /** Drawn over the player (inside its box, which carries `group/slide`). */
  overlay?: ReactNode
  /**
   * Sets `data-hover` on the box. The page gets no pointer events while the pointer is over the
   * sandboxed deck (an out-of-process frame), so `:hover` never applies to the box; the caller
   * tracks the pointer around the player instead.
   */
  hovered?: boolean
}

export function HtmlDeckPlayer({ htmlUrl, slideSize, deckName, slide, overlay, hovered }: HtmlDeckPlayerProps) {
  const t = useTranslations("deckSurface.slides")
  const width = slideSize?.width ?? 1920
  const height = slideSize?.height ?? 1080
  const frame = useRef<HtmlDeckFrameHandle>(null)
  const { port, portal } = useSpeakerWindow({ htmlUrl, deckName, slideSize })
  const refused = useCallback(() => notifyError(t("errorSpeakerView")), [t])
  const speaker = useSpeakerControls(frame, port, refused)
  const maxWidth = `calc((100vh - 170px) * ${width / height})`

  return (
    <>
      <div
        className="group/slide slide-shadow relative mx-auto w-full overflow-hidden rounded-lg bg-black"
        style={{ aspectRatio: `${width}/${height}`, maxWidth }}
        data-hover={hovered ? "" : undefined}
      >
        <HtmlDeckFrame
          ref={frame}
          src={htmlUrl}
          build={previewIdentity(htmlUrl.split("#")[0])}
          title={deckName}
          slide={slide ?? undefined}
          onState={speaker.onState}
          onNotes={speaker.onNotes}
        />
        {overlay}
      </div>
      <div className="mx-auto mt-2 flex w-full justify-end" style={{ maxWidth }}>
        <button
          type="button"
          onClick={speaker.open}
          className="inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 text-xs text-muted-foreground transition-colors hover:bg-accent hover:text-foreground"
          aria-keyshortcuts="S"
          title={t("speakerViewHint")}
        >
          <NotebookText className="h-3.5 w-3.5" />
          {t("speakerView")}
        </button>
      </div>
      {portal}
    </>
  )
}
