// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * TEMPORARY: what the deck viewer draws until the deck surface has its root (`DeckSurface`,
 * design PR 5). It takes the same props, writes the same root attributes (design §10.3) and
 * keeps the header row (the deck's title, and `headerSlot` at its right end) in one place in
 * every state, collapsed too. Under it, the state of the reading: the slide count of the
 * outline once the deck is read, so the following is seen at work. It calls no port. When
 * `DeckSurface` lands, App.tsx imports it instead, and this file and the
 * `mcpViews.deckViewer.pending.*` words are deleted.
 */

import { useEffect, useRef, useState, type JSX } from "react"
import { useTranslations } from "next-intl"
import type { DeckSnapshot, DeckSurfaceProps } from "@/deck-surface"

/** The narrowest root laid out as a page, in px (design §6.8). */
const WIDE_MIN = 1024

function titleOf(deck: DeckSnapshot): string {
  return deck.title ?? deck.location?.split("/").filter(Boolean).pop() ?? deck.deckId
}

const AGAIN =
  "self-start rounded-md border border-border px-3 py-1.5 text-sm font-medium text-foreground hover:bg-background-hover " +
  "focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-ring"

export function PendingSurface({ read, placement, headerSlot }: DeckSurfaceProps): JSX.Element {
  const t = useTranslations("mcpViews.deckViewer")
  const root = useRef<HTMLDivElement>(null)
  // With the height the parent's, the root's own width says whether it reads as a page.
  const [measuredWide, setMeasuredWide] = useState(false)
  const fill = placement.height === "fill"
  useEffect(() => {
    const node = root.current
    if (!fill || !node || typeof ResizeObserver !== "function") return
    const observer = new ResizeObserver(() => setMeasuredWide(node.clientWidth >= WIDE_MIN))
    observer.observe(node)
    return () => observer.disconnect()
  }, [fill])

  const wide = placement.height === "content" ? placement.wide : measuredWide
  const collapsed = placement.height === "content" && placement.collapsed === true
  const title = read.status === "ready" ? titleOf(read.deck) : t("pending.title")

  return (
    <div
      ref={root}
      data-surface="root"
      data-placement={placement.height}
      data-layout={wide ? "wide" : "compact"}
      data-collapsed={collapsed ? "true" : undefined}
      data-state={read.status}
      className={`mx-auto flex w-full max-w-[1440px] flex-col gap-3 text-foreground ${fill ? "h-full" : ""}`}
    >
      <header className="flex min-h-9 items-center gap-2">
        <h1 className="min-w-0 flex-1 truncate text-sm font-semibold">{title}</h1>
        {headerSlot}
      </header>
      {!collapsed && read.status === "loading" && (
        <p role="status" className="text-sm text-foreground-muted">{t("pending.loading")}</p>
      )}
      {!collapsed && read.status === "failed" && (
        <div className="flex flex-col gap-2">
          <p role="alert" className="text-sm text-danger-text">{read.message}</p>
          {read.retry && <button type="button" className={AGAIN} onClick={read.retry}>{t("tryAgain")}</button>}
        </div>
      )}
      {!collapsed && read.status === "ready" && (
        <div className="flex flex-col gap-2">
          <p className="text-sm">{t("pending.slides", { count: read.deck.slides.length })}</p>
          <p className="text-xs text-foreground-muted">{t("pending.notice")}</p>
          {read.problem && (
            <>
              <p role="status" className="text-sm text-foreground-secondary">{read.problem.message}</p>
              {read.problem.retry && <button type="button" className={AGAIN} onClick={read.problem.retry}>{t("tryAgain")}</button>}
            </>
          )}
        </div>
      )}
    </div>
  )
}
