// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * DeckSurface — the deck surface's root: what a reader sees and does with a deck, the same
 * wherever it is placed. The outer part passes what it read (`read`), the ports it can serve,
 * where the surface sits (`placement`) and what the agent is doing (`agent`); the surface
 * holds everything else (design §2.2, §6.1):
 *
 * - the tab: the first one (§2.2), the automatic switch with its three rules, held back while
 *   the reader is editing, with a dot on the tab it held back (§3 item 1), the reader's choice;
 * - the selected slide, and a slide asked for from outside (`reveal`, each `seq` once);
 * - the state reset when the reading leaves `ready` or shows another deck (and the speaker
 *   view closed then);
 * - the notices, the keys, the outline's edits and the comments, whose providers sit here so
 *   they outlive a change of tab.
 *
 * In the tree, in this order: the notice, the keys, the outline's store, the comment tool, the
 * header (in every state of the reading and when collapsed, always at this place), then the
 * panels inside a boundary that keeps a panel's failure to the panels. Collapsed, the panels
 * stay mounted in a hidden cell, so what they read is kept and unfolding asks for nothing
 * again; nothing in them is active then, so the Slides tab's blocks stop. While the
 * deck is loading or could not be read the panels' place says so; with no deck yet (`empty`)
 * every tab says "not yet" (or "making" while the agent works).
 *
 * In `content` (an inline view, as tall as its content) the four panels share one grid cell
 * whose height is the Slides panel's own (design §6.8): that panel keeps its place while
 * another tab is shown (`visibility: hidden`), and the other tabs fill the cell and scroll
 * inside it, so a change of tab does not change the view's height. A brief shown whole, and
 * the art direction while the view is wide or shown whole, are as tall as they are while
 * their tab is shown. Before there are slides, the Slides tab's placeholder (its layout with
 * nothing in it) holds the height.
 *
 * The root carries the DOM contract of design §10.3 (`data-surface="root"`, `data-placement`,
 * `data-layout`, `data-collapsed`, `data-state`).
 */

"use client"

import { useCallback, useEffect, useId, useImperativeHandle, useMemo, useRef, useState, type FocusEvent, type ReactNode, type Ref } from "react"
import { useTranslations } from "next-intl"
import type { DeckRead, DeckSurfaceHandle, DeckSurfaceProps, SurfaceState, SurfaceTab } from "@/deck-surface/ports"
import { ArtPanel } from "@/deck-surface/art/ArtPanel"
import { BriefPanel } from "@/deck-surface/brief/BriefPanel"
import { isTypingTarget } from "@/deck-surface/comments/interaction"
import { ReviewCommentCard } from "@/deck-surface/comments/ReviewCommentCard"
import { ReviewKeyboard } from "@/deck-surface/comments/ReviewKeyboard"
import { ReviewProvider, useReview } from "@/deck-surface/comments/ReviewProvider"
import { Header } from "@/deck-surface/header/Header"
import { TABS, panelId, tabId } from "@/deck-surface/header/SurfaceTabs"
import { OutlinePanel } from "@/deck-surface/outline/OutlinePanel"
import { OutlineWaiting } from "@/deck-surface/outline/OutlineWaiting"
import { OutlineProvider } from "@/deck-surface/outline/store"
import { SlidesPanel, SlidesPlaceholder } from "@/deck-surface/slides/SlidesPanel"
import { SlidesWaiting } from "@/deck-surface/slides/SlidesWaiting"
import { ReadState } from "@/deck-surface/states/ReadState"
import { SurfaceKeysProvider } from "@/deck-surface/state/keys"
import { useSurfaceLayout } from "@/deck-surface/state/layout"
import { initialCore, pickTab, selectSlide, syncFromProps, type SurfaceCore } from "@/deck-surface/state/store"
import { PanelBoundary } from "@/deck-surface/ui/PanelBoundary"
import { NoticeProvider, useNotice } from "@/deck-surface/ui/Notice"

export type DeckSurfaceRootProps = DeckSurfaceProps & { ref?: Ref<DeckSurfaceHandle> }

export function DeckSurface(props: DeckSurfaceRootProps) {
  const { read, placement } = props
  const root = useRef<HTMLDivElement>(null)
  const measured = useSurfaceLayout(root)
  const content = placement.height === "content"
  const layout = placement.height === "content" ? (placement.wide ? "wide" : "compact") : measured
  const collapsed = placement.height === "content" && !!placement.collapsed
  const onScreen = placement.active !== false

  // Focus in a text field inside the surface is editing: an automatic switch waits.
  const [typing, setTyping] = useState(false)
  const onFocus = (event: FocusEvent) => setTyping(isTypingTarget(event.target as Element))
  const onBlur = (event: FocusEvent) => {
    const next = event.relatedTarget as Element | null
    setTyping(!!next && !!root.current?.contains(next) && isTypingTarget(next))
  }

  return (
    <div
      ref={root}
      data-surface="root"
      data-deck-surface=""
      data-placement={placement.height}
      data-layout={layout}
      data-collapsed={collapsed ? "true" : undefined}
      data-state={read.status}
      onFocus={onFocus}
      onBlur={onBlur}
      className={`surface-root group/surface @container/surface flex min-w-0 flex-col ${content ? "relative mx-auto w-full max-w-[1440px]" : "h-full"}`}
    >
      <NoticeProvider followVisible={content}>
        <SurfaceKeysProvider root={root} enabled={onScreen && !collapsed}>
          <Surface {...props} typing={typing} collapsed={collapsed} onScreen={onScreen} />
        </SurfaceKeysProvider>
      </NoticeProvider>
    </div>
  )
}

/** What the comment tool's state means for the surface, from inside its provider. */
function ReviewWatch({ onToolOn, onUnsent, onEditor }: { onToolOn(): void; onUnsent(count: number): void; onEditor(open: boolean): void }) {
  const review = useReview()
  const toolOn = !!review?.enabled && review.slugs.length > 0 && review.toolOn
  const unsent = review?.enabled ? review.readyDrafts.length : 0
  const editing = !!review?.enabled && review.editor !== null
  // Turning the comment tool on shows the slides, where frames are drawn (R1.5).
  const prevToolOn = useRef(false)
  useEffect(() => {
    if (toolOn && !prevToolOn.current) onToolOn()
    prevToolOn.current = toolOn
  }, [toolOn, onToolOn])
  useEffect(() => { onUnsent(unsent) }, [unsent, onUnsent])
  useEffect(() => { onEditor(editing) }, [editing, onEditor])
  return null
}

interface SurfaceProps extends DeckSurfaceRootProps {
  typing: boolean
  collapsed: boolean
  onScreen: boolean
}

interface Held { core: SurfaceCore; handled: number | null }

const NO_PROBLEM_RETRY = undefined

function Surface({
  read, ports, placement, agent, initialTab, reveal, onRevealed, headerSlot, onState, onExpandRequest, ref, typing, collapsed, onScreen,
}: SurfaceProps) {
  const notify = useNotice()
  const tStates = useTranslations("deckSurface.states")
  const tNotice = useTranslations("deckSurface.notice")
  const idBase = useId()
  const busy = agent?.busy ?? false
  const deck = read.status === "ready" ? read.deck : null
  const content = placement.height === "content"
  const wide = placement.height === "content" && placement.wide
  // Inline: whether the document tabs keep to the Slides tab's height or are shown whole (one choice for both).
  const [whole, setWhole] = useState(false)
  const fit = useMemo(() => ({ whole, onToggle: () => setWhole((on) => !on) }), [whole])

  /* ── What the panels report ── */
  const [outlineDirty, setOutlineDirty] = useState(false)
  const [outlineDragging, setOutlineDragging] = useState(false)
  const [frameDragging, setFrameDragging] = useState(false)
  const [cardOpen, setCardOpen] = useState(false)
  const [unsent, setUnsent] = useState(0)
  const [trayOpen, setTrayOpen] = useState(0)
  const editing = outlineDirty || outlineDragging || frameDragging || cardOpen || typing

  /* ── The surface's state, from its props (state/store.ts), applied during render ── */
  const [held, setHeld] = useState<Held>(() => ({ core: initialCore(agent?.phase ?? null, initialTab), handled: null }))
  const synced = syncFromProps(held.core, { read, agent, reveal, initialTab, editing, lastRevealSeq: held.handled })
  if (synced.core !== held.core || synced.revealedSeq !== null) {
    setHeld({ core: synced.core, handled: synced.revealedSeq ?? held.handled })
    if (synced.core.resets !== held.core.resets) {
      // What the panels reported belongs to the state that was dropped.
      setOutlineDirty(false)
      setOutlineDragging(false)
      setFrameDragging(false)
      setCardOpen(false)
      setUnsent(0)
    }
  }
  const core = synced.core

  const pick = useCallback((tab: SurfaceTab) => setHeld((h) => ({ ...h, core: pickTab(h.core, tab) })), [])
  const select = useCallback((slug: string) => setHeld((h) => ({ ...h, core: selectSlide(h.core, slug) })), [])
  const showSlide = useCallback((slug: string) => setHeld((h) => ({ ...h, core: selectSlide(pickTab(h.core, "slides"), slug) })), [])
  const showSlides = useCallback(() => pick("slides"), [pick])
  const onPickTab = (tab: SurfaceTab) => {
    if (collapsed) onExpandRequest?.()
    pick(tab)
  }

  /* ── After the render: the reveal handled, the speaker view closed on a reset, what is shown ── */
  const live = useRef({ onRevealed, onState, speaker: ports.speaker })
  useEffect(() => { live.current = { onRevealed, onState, speaker: ports.speaker } })
  const told = useRef<number | null>(null)
  useEffect(() => {
    if (held.handled === null || told.current === held.handled) return
    told.current = held.handled
    live.current.onRevealed?.(held.handled)
  }, [held.handled])
  const resets = useRef(core.resets)
  useEffect(() => {
    if (resets.current === core.resets) return
    resets.current = core.resets
    live.current.speaker?.close()
  }, [core.resets])
  const reported = useRef<string | null>(null)
  const dragging = outlineDragging || frameDragging
  useEffect(() => {
    const state: SurfaceState = { tab: core.tab, slide: core.selected, unsentComments: unsent, outlineDirty, dragging }
    // After a reset the start is told once, even when it reads as the last value told.
    const key = JSON.stringify([core.resets, state])
    if (reported.current === key) return
    reported.current = key
    live.current.onState?.(state)
  }, [core.tab, core.selected, core.resets, unsent, outlineDirty, dragging])

  // Trouble reading the deck again, while it is shown: an error notice, with the problem's retry
  // ("Reload" while still following, "Resume following" once stopped). The deck stays. A new
  // problem takes the place of the one before; the notice goes when the problem does.
  const problem = read.status === "ready" ? read.problem : undefined
  const problemKey = problem ? `${problem.kind}\n${problem.message}` : null
  const latestProblem = useRef(problem)
  useEffect(() => { latestProblem.current = problem })
  useEffect(() => {
    const now = latestProblem.current
    if (!problemKey || !now) return
    return notify({
      kind: "error",
      text: now.message,
      action: now.retry
        ? { label: now.kind === "stale" ? tStates("reload") : tNotice("resumeFollowing"), run: () => latestProblem.current?.retry?.() }
        : undefined,
    })
  }, [problemKey, notify, tStates, tNotice])

  useImperativeHandle(ref, () => ({
    showComments: () => {
      pick("slides")
      setTrayOpen((n) => n + 1)
    },
  }), [pick])

  /* ── What is drawn ── */
  const slides = deck?.slides
  const stampedKey = (slides ?? []).filter((s) => s.stamp !== null).map((s) => s.slug).join(" ")
  const stamped = useMemo(() => (stampedKey ? stampedKey.split(" ") : []), [stampedKey])
  const commentsOn = !!deck && !!ports.submitComments && !!ports.tellChat && stamped.length > 0
  // A deck with slides shows its stage even when none is built yet (each says "Not built yet", §6.11).
  const slidesInFlow = !!deck && (deck.slides.length > 0 || !!deck.htmlDeck)
  const reading = read.status === "loading" || read.status === "failed"
  const active = (tab: SurfaceTab) => core.tab === tab && onScreen && !collapsed

  const panel = (tab: SurfaceTab): ReactNode => {
    if (reading) return null
    switch (tab) {
      case "slides":
        return slidesInFlow && deck
          ? (
            <SlidesPanel
              key={deck.deckId}
              snapshot={deck}
              ports={ports}
              active={active("slides")}
              selected={core.selected}
              onSelect={select}
              revealed={core.revealed}
              trayOpen={trayOpen}
              placement={placement.height}
            />
          )
          : core.tab === "slides" && <SlidesWaiting busy={busy} />
      case "artDirection":
        // Kept drawn under the other tabs: what it read (the styles, the templates) stays while the deck is open.
        // Without a deck yet it says there is none (no gallery to choose from: design §6.11).
        return (
          <ArtPanel
            key={`art:${deck?.deckId ?? ""}`}
            snapshot={deck}
            ports={deck ? ports : null}
            busy={busy}
            active={active("artDirection")}
            placement={placement.height}
            fit={content && !wide ? fit : undefined}
          />
        )
      case "brief":
        return core.tab === "brief" && (
          <BriefPanel brief={deck?.brief ?? null} approved={deck?.outline != null} busy={busy} openLink={ports.openLink} fit={content ? fit : undefined} />
        )
      case "outline":
        if (core.tab !== "outline") return null
        return deck?.outline != null ? <OutlinePanel check={deck.check} tellChat={ports.tellChat} /> : <OutlineWaiting busy={busy} />
    }
  }

  return (
    <OutlineProvider
      deckId={deck?.deckId ?? null}
      outline={deck?.outline ?? null}
      ports={ports}
      agentBusy={busy}
      onDirtyChange={setOutlineDirty}
      onDraggingChange={setOutlineDragging}
    >
      <ReviewProvider
        deckId={deck?.deckId ?? null}
        slugs={stamped}
        slideSize={deck?.slideSize}
        enabled={!!deck && !!ports.tellChat}
        agentBusy={busy}
        onReveal={showSlide}
        createRequest={ports.submitComments}
        storage={ports.storage}
        notify={notify}
        onDraggingChange={setFrameDragging}
      >
        <ReviewWatch onToolOn={showSlides} onUnsent={setUnsent} onEditor={setCardOpen} />
        <Header
          snapshot={deck}
          tabs={{
            idBase,
            tab: core.tab,
            onPick: onPickTab,
            disabled: reading,
            written: { brief: deck?.brief != null, artDirection: deck?.artDirection != null, outline: deck?.outline != null },
            slides: { done: stamped.length, total: slides?.length ?? 0 },
            held: core.held,
          }}
          operations={deck ? ports.operations : undefined}
          slot={headerSlot}
        />
        <PanelBoundary onRetry={read.status === "ready" ? read.problem?.retry : NO_PROBLEM_RETRY} resetKey={deck?.deckId ?? null}>
          <Cell content={content} hidden={collapsed}>
            {reading && <ReadState read={read as Extract<DeckRead, { status: "loading" } | { status: "failed" }>} />}
            {content && !slidesInFlow && <SlidesPlaceholder size={deck ? deck.slideShape ?? deck.slideSize : null} tray={deck ? !!ports.tellChat : true} />}
            {TABS.map((tab) => {
              const shown = !reading && core.tab === tab
              // Inline, where each panel stands in the shared cell (the comment above the component).
              const keepsPlace = content && tab === "slides" && slidesInFlow
              const ownHeight = shown && ((tab === "brief" && whole) || (tab === "artDirection" && (wide || whole)))
              const place = !content ? "flex min-h-0 flex-1 flex-col"
                : keepsPlace || ownHeight ? `flex min-w-0 flex-col ${keepsPlace && !shown ? "invisible" : ""}`
                  : "absolute inset-0 flex min-h-0 min-w-0 flex-col overflow-auto"
              return (
                <div
                  key={tab}
                  role="tabpanel"
                  id={panelId(idBase, tab)}
                  aria-labelledby={tabId(idBase, tab)}
                  data-surface="panel"
                  data-tab={tab}
                  hidden={keepsPlace ? undefined : !shown}
                  aria-hidden={keepsPlace && !shown ? true : undefined}
                  inert={keepsPlace && !shown ? true : undefined}
                  className={place}
                >
                  {panel(tab)}
                </div>
              )
            })}
          </Cell>
          {commentsOn && core.tab === "slides" && !collapsed && (
            <>
              <ReviewKeyboard />
              <ReviewCommentCard />
            </>
          )}
        </PanelBoundary>
      </ReviewProvider>
    </OutlineProvider>
  )
}

/**
 * The panels' box: inline, the one grid cell they share; filling the parent, a column that
 * fills it. One element in both, so a change of placement (full screen and back) keeps the
 * panels mounted, and what they show and run.
 */
function Cell({ content, hidden, children }: { content: boolean; hidden?: boolean; children: ReactNode }) {
  const className = content ? "relative grid min-w-0 grid-cols-[minmax(0,1fr)] [&>*]:[grid-area:1/1]" : "flex min-h-0 min-w-0 flex-1 flex-col"
  return <div className={className} hidden={hidden}>{children}</div>
}
