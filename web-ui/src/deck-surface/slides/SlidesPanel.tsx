// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * SlidesPanel — the Slides tab: one slide on the stage, every slide as a thumbnail, the keys,
 * and the tray of comments not sent yet (beside the stage when the surface is 1100 px and
 * wider, under it otherwise; `TRAY_SIDE_MIN`).
 *
 * Which slide is selected belongs to the surface's root (it outlives the tab); the panel tells it
 * what the reader chose (a thumbnail, ← →, previous and next, a move inside the HTML deck's
 * player) and where the stage follows a changed slide (`followChange`). The panel keeps what
 * only the stage needs: what each slide was last drawn with, the drawing going on, the slide
 * waiting for it to end, when the reader last chose.
 *
 * ← → move between slides and S toggles PPTX notes or opens the HTML speaker view,
 * while the focus is in the surface or on the page's body and not in a field; they do nothing
 * while the panel is not shown. The line under the stage says so, and says when an HTML block
 * has the keys instead.
 *
 * In `content` (an inline view) the panel's height is its content's: the stage is as wide as
 * the panel allows, and what sits beside it (the column of thumbnails, the tray beside it)
 * takes the stage's height and scrolls inside it, so the panel's height H does not grow with
 * the number of slides or comments (§6.8). The panel then keeps its place while another tab
 * is shown; the surface's root hides it.
 */

"use client"

import { useCallback, useEffect, useMemo, useRef, useState } from "react"
import { ArrowLeft, ArrowRight } from "lucide-react"
import { useTranslations } from "next-intl"
import type { DeckPorts, DeckSnapshot, RevealState, SlideBlock, SpeakerLive } from "@/deck-surface/ports"
import { useReview } from "@/deck-surface/comments/ReviewProvider"
import { Tray } from "@/deck-surface/comments/Tray"
import { slideChapters } from "@/deck-surface/outline/chapters"
import { useSurfaceKeys } from "@/deck-surface/state/keys"
import { useNotice } from "@/deck-surface/ui/Notice"
import { BlockFrames } from "./BlockFrames"
import { afterDrawing, followAllowed, nextStageSlide, seedDrawn, shouldDraw } from "./followChange"
import type { HtmlDeckFrameHandle } from "./HtmlDeckFrame"
import { ARROW, STAGE_ROW, Stage, type StagePlayer, type StageShow } from "./Stage"
import { THUMB, THUMBS, THUMBS_COUNT, THUMBS_LIST, THUMB_LABEL, Thumbnails } from "./Thumbnails"
import { slideTitles } from "./titles"
import { useSlideContents } from "./useSlideContents"

interface SlidesPanelProps {
  snapshot: DeckSnapshot
  ports: DeckPorts
  /** The Slides tab is shown. */
  active: boolean
  selected: string | null
  /** The reader chose a slide, or the stage followed a change. */
  onSelect(slug: string): void
  /** Counts each slide shown from outside (`reveal`): a choice of the reader's, which moves the player too. */
  revealed: number
  /** Each new value opens the tray (`DeckSurfaceHandle.showComments`). */
  trayOpen?: number
  placement?: "fill" | "content"
}

/** The surface's width from which the tray sits beside the stage. */
export const TRAY_SIDE_MIN = 1100

/** Whether a key press belongs to a field (the chat box, a comment) rather than the slides. */
function typing(target: EventTarget | null): boolean {
  const el = target as HTMLElement | null
  return !!el && (el.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(el.tagName ?? ""))
}

const slidesKey = (slides: DeckSnapshot["slides"]) => slides.map((s) => `${s.slug}:${s.stamp ?? ""}`).join("\n")

export function SlidesPanel({ snapshot, ports, active, selected, onSelect, revealed, trayOpen = 0, placement = "fill" }: SlidesPanelProps) {
  const t = useTranslations("deckSurface.slides")
  const review = useReview()
  const notify = useNotice()
  const content = placement === "content"
  const slides = snapshot.slides
  const contents = useSlideContents(ports.loadSlide, active)
  const titles = useMemo(() => slideTitles(snapshot.outline, slides.map((s) => s.slug)), [snapshot.outline, slides])
  const chapters = useMemo(() => slideChapters(snapshot.outline), [snapshot.outline])
  const index = selected === null ? -1 : slides.findIndex((s) => s.slug === selected)
  const slide = index >= 0 ? slides[index] : null
  const toolOn = !!review?.enabled && review.slugs.length > 0 && review.toolOn
  const playing = !!snapshot.htmlDeck && !toolOn

  /* ── What was drawn, and the drawing ── */
  const [drawn, setDrawn] = useState(() => seedDrawn(slides))
  const [drawing, setDrawing] = useState(false)
  const [waiting, setWaiting] = useState<string | null>(null)
  const [blanked, setBlanked] = useState(0)
  const [reducedMotion, setReducedMotion] = useState(false)
  useEffect(() => {
    const query = typeof window !== "undefined" ? window.matchMedia?.("(prefers-reduced-motion: reduce)") : undefined
    if (!query) return
    setReducedMotion(query.matches)
    const change = () => setReducedMotion(query.matches)
    query.addEventListener?.("change", change)
    return () => query.removeEventListener?.("change", change)
  }, [])

  /* ── The reader's choices ── */
  const lastPick = useRef(0)
  const fromPlayer = useRef<string | null>(null)
  const pick = useCallback((slug: string) => {
    lastPick.current = Date.now()
    setWaiting(null)
    onSelect(slug)
  }, [onSelect])
  const step = useCallback((by: number) => {
    const next = slides[index + by]
    if (next) pick(next.slug)
  }, [slides, index, pick])
  useEffect(() => {
    if (!revealed) return
    lastPick.current = Date.now()
    setWaiting(null)
  }, [revealed])

  // A frame chosen elsewhere (the chat's list of drafts) brings its slide onto the stage.
  const chosenFrame = review?.selected ?? null
  const chosenSlide = chosenFrame ? review?.drafts.find((d) => d.name === chosenFrame)?.slide ?? null : null
  useEffect(() => {
    if (chosenSlide && slides.some((s) => s.slug === chosenSlide)) onSelect(chosenSlide)
  }, [chosenSlide, slides, onSelect])

  /* ── Following a changed slide ── */
  const editing = !!review?.editor || !!review?.isDragging()
  const canFollow = () => followAllowed({ active, toolOn, editing, lastPick: lastPick.current, now: Date.now() })
  const followRef = useRef({ canFollow, selected, waiting, drawing, reducedMotion })
  useEffect(() => { followRef.current = { canFollow, selected, waiting, drawing, reducedMotion } })
  const prevSlides = useRef(slides)
  const key = slidesKey(slides)
  useEffect(() => {
    const prev = prevSlides.current
    prevSlides.current = slides
    if (prev === slides) return
    const f = followRef.current
    const next = nextStageSlide(prev, slides, { stage: f.selected, waiting: f.waiting, drawing: f.drawing, reducedMotion: f.reducedMotion, canFollow: f.canFollow() })
    setWaiting(next.waiting)
    if (next.stage !== null && next.stage !== f.selected) onSelect(next.stage)
  // The stamps are what matter: a new array with the same stamps is no reading of note.
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key])
  const wasDrawing = useRef(false)
  useEffect(() => {
    const ended = wasDrawing.current && !drawing
    wasDrawing.current = drawing
    if (!ended) return
    const f = followRef.current
    const next = afterDrawing({ stage: f.selected, waiting: f.waiting, canFollow: f.canFollow() }, slides)
    setWaiting(null)
    if (next.stage !== null && next.stage !== f.selected) onSelect(next.stage)
  }, [drawing, slides, onSelect])

  /* ── What the stage shows ── */
  const stamp = slide?.stamp ?? null
  useEffect(() => {
    if (slide && stamp !== null && !playing) contents.load(slide.slug, stamp)
  }, [contents, slide, stamp, playing])
  const entry = slide && stamp !== null ? contents.get(slide.slug, stamp) : undefined
  const entryKey = slide && stamp !== null ? `${slide.slug}\n${stamp}` : null

  // Whether to draw is decided once, when the content arrives; the slide then counts as drawn.
  const [decision, setDecision] = useState<{ key: string; draw: boolean } | null>(null)
  const [previous, setPrevious] = useState<{ key: string; content: NonNullable<Extract<StageShow, { kind: "content" }>["content"]> } | null>(null)
  if (entry?.status === "ready" && entryKey && decision?.key !== entryKey) {
    const parts = entry.content.kind === "svg" ? entry.content.parts : []
    setDecision({ key: entryKey, draw: shouldDraw(drawn, slide!.slug, stamp!, parts, active) })
    setPrevious({ key: entryKey, content: entry.content })
  }
  useEffect(() => {
    if (!decision || !slide || stamp === null || decision.key !== entryKey) return
    setDrawn((map) => (map.get(slide.slug) === stamp ? map : new Map(map).set(slide.slug, stamp)))
  }, [decision, entryKey, slide, stamp])

  let show: StageShow
  if (!slide) show = { kind: "empty" }
  else if (stamp === null) show = { kind: "none", reason: slide.built === false ? "not-built" : "no-preview" }
  else if (entry?.status === "ready") show = { kind: "content", key: entryKey!, content: entry.content, draw: decision?.key === entryKey && decision.draw }
  else if (entry?.status === "failed") show = { kind: "failed", message: entry.message, retry: () => contents.retry(slide.slug, stamp) }
  else show = { kind: "loading", previous: previous && previous.key !== entryKey ? previous : null }

  /* ── HTML blocks: while the stage is shown and not drawing ── */
  // `changed`: the outer part says the documents were changed on their way here, so the picture stays.
  const [blocks, setBlocks] = useState<{ key: string; blocks: SlideBlock[]; changed?: boolean } | null>(null)
  const svgBlocks = show.kind === "content" && show.content.kind === "svg" ? show.content.blocks.length : 0
  const loadBlocks = ports.loadBlocks
  useEffect(() => {
    if (!loadBlocks || !svgBlocks || !active || !slide || stamp === null || blocks?.key === entryKey) return
    let live = true
    const forKey = entryKey!
    loadBlocks(slide.slug, stamp).then(
      (found) => {
        if (!live) return
        if (!Array.isArray(found)) setBlocks({ key: forKey, blocks: [], changed: true })
        else setBlocks({ key: forKey, blocks: found.length === svgBlocks ? found : [] })
      },
      () => { if (live) setBlocks({ key: forKey, blocks: [] }) },
    )
    return () => { live = false }
  }, [loadBlocks, svgBlocks, active, slide, stamp, entryKey, blocks?.key])
  const running = active && !drawing && blocks?.key === entryKey && blocks.blocks.length > 0 ? <BlockFrames slug={slide?.slug ?? ""} blocks={blocks.blocks} /> : null

  /* ── The HTML deck's player and the speaker view ── */
  const frame = useRef<HtmlDeckFrameHandle>(null)
  const [jump, setJump] = useState(() => (index >= 0 ? { index, seq: 1 } : undefined))
  useEffect(() => {
    if (selected !== null && selected === fromPlayer.current) {
      fromPlayer.current = null
      return
    }
    if (index >= 0) setJump((j) => (j && j.index === index ? j : { index, seq: (j?.seq ?? 0) + 1 }))
  }, [selected, index])
  useEffect(() => {
    if (revealed && index >= 0) setJump((j) => ({ index, seq: (j?.seq ?? 0) + 1 }))
  // A reveal moves the player even to the slide it is on.
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [revealed])
  const [playerState, setPlayerState] = useState<RevealState | null>(null)
  const [notes, setNotes] = useState("")
  const speaker = ports.speaker
  const live = useMemo<SpeakerLive>(() => ({
    state: playerState,
    notes,
    next: () => frame.current?.call("next"),
    prev: () => frame.current?.call("prev"),
  }), [playerState, notes])
  useEffect(() => { speaker?.update(live) }, [speaker, live])
  const speakerRef = useRef(speaker)
  useEffect(() => { speakerRef.current = speaker })
  useEffect(() => () => speakerRef.current?.close(), [])
  const openSpeaker = useCallback(() => {
    try {
      speaker?.open(live)
    } catch {
      notify({ kind: "error", text: t("errorSpeakerView") })
    }
  }, [speaker, live, notify, t])
  const onPlayerState = useCallback((state: RevealState) => {
    setPlayerState(state)
    if (speaker) frame.current?.call("getSlideNotes")
    const at = slides[state.indexh]?.slug
    if (at && at !== followRef.current.selected) {
      fromPlayer.current = at
      setJump((j) => (j ? { ...j, index: state.indexh } : j))
      pick(at)
    }
  }, [speaker, slides, pick])
  const player = useMemo<StagePlayer | null>(() => (playing
    ? { slide: jump, onState: onPlayerState, onNotes: setNotes, onSpeaker: speaker ? openSpeaker : undefined }
    : null), [playing, jump, onPlayerState, speaker, openSpeaker])

  const [notesOpen, setNotesOpen] = useState(false)
  const pptx = snapshot.format === "pptx" && slide?.notes !== undefined

  /* ── Keys ── */
  const [blockHasKeys, setBlockHasKeys] = useState(false)
  useSurfaceKeys(({ event: e, active: focus }) => {
    if (e.altKey || e.ctrlKey || e.metaKey) return
    if (typing(focus) || focus?.closest?.('[role="tablist"],[role="menu"]')) return
    if (e.key === "ArrowLeft" || e.key === "ArrowRight") {
      e.preventDefault()
      step(e.key === "ArrowLeft" ? -1 : 1)
    } else if ((e.key === "s" || e.key === "S") && !e.repeat && !e.shiftKey && (player?.onSpeaker || pptx)) {
      e.preventDefault()
      if (player?.onSpeaker) player.onSpeaker()
      else setNotesOpen((open) => !open)
    }
  }, { enabled: active })
  useEffect(() => {
    if (!active) return
    // An HTML block that has the focus has the keys too: say so until the page has them back.
    const onBlur = () => setTimeout(() => setBlockHasKeys(!!document.activeElement?.closest?.("[data-html-block]")), 0)
    const onFocus = () => setBlockHasKeys(false)
    window.addEventListener("blur", onBlur)
    window.addEventListener("focus", onFocus)
    return () => {
      window.removeEventListener("blur", onBlur)
      window.removeEventListener("focus", onFocus)
    }
  }, [active])

  /* ── Comments by slide ── */
  const drafts = review?.enabled ? review.drafts : null
  const comments = useMemo(() => {
    const counts = new Map<string, number>()
    for (const d of drafts ?? []) counts.set(d.slide, (counts.get(d.slide) ?? 0) + 1)
    return counts
  }, [drafts])

  /* ── The tray: beside the stage on a wide surface, else under it ── */
  const trayOn = !!review?.enabled && !!ports.tellChat
  const panelRef = useRef<HTMLDivElement>(null)
  const [side, setSide] = useState(false)
  useEffect(() => {
    const el = panelRef.current
    if (!el || typeof ResizeObserver === "undefined") return
    const observer = new ResizeObserver(([entry]) => {
      // Hidden under another tab the panel has no width: keep the last placement.
      if (entry && entry.contentRect.width > 0) setSide(entry.contentRect.width >= TRAY_SIDE_MIN)
    })
    observer.observe(el)
    return () => observer.disconnect()
  }, [])
  const [headerVisible, setHeaderVisible] = useState(true)
  const [opened, setOpened] = useState(0)
  const unsent = review?.enabled ? review.readyDrafts.length : 0
  // The tray's title row out of view (a tray under the stage, below the fold): its count beside "Comment".
  const countButton = trayOn && !side && !headerVisible && unsent > 0 ? { count: unsent, onShow: () => setOpened((n) => n + 1) } : null

  return (
    <div ref={panelRef} data-surface-slides="" hidden={!content && !active} className={PANEL}>
      <div className={slidesGridClass({ trayOn, content })}>
        <div data-slide-scroller="" className={STAGE_COLUMN + " @min-[1280px]/surface:flex-row"}>
          <div className="flex min-h-0 min-w-0 flex-1 flex-col gap-2">
            <Stage
              snapshot={snapshot}
              slug={slide?.slug ?? null}
              index={index}
              title={slide ? titles.get(slide.slug) ?? null : null}
              show={show}
              player={player}
              playerRef={frame}
              reducedMotion={reducedMotion}
              onDrawing={setDrawing}
              onBlanked={setBlanked}
              blocks={running}
              onPrev={() => step(-1)}
              onNext={() => step(1)}
              countButton={countButton}
              placement={placement}
            />
            <p className={KEYS_LINE}>
              {blockHasKeys ? t("keysInBlock") : (
                <>
                  <span className={KEYS_ITEM}>
                    <kbd className={KEY}><ArrowLeft className="h-3 w-3" /></kbd>
                    <kbd className={KEY}><ArrowRight className="h-3 w-3" /></kbd>
                    {t("keySlide")}
                  </span>
                  {pptx && (
                    <button type="button" aria-pressed={notesOpen} aria-label={t("pptxNotes")}
                      className="inline-flex items-center gap-1 rounded px-1 hover:bg-background-hover aria-pressed:bg-background-hover"
                      onClick={() => setNotesOpen((open) => !open)}>
                      <kbd className={KEY}>{t("speakerKey")}</kbd>
                      {t("pptxNotes")}
                    </button>
                  )}
                  {player?.onSpeaker && (
                    <span className="inline-flex items-center gap-1">
                      <kbd className={KEY}>{t("speakerKey")}</kbd>
                      {t("keySpeaker")}
                    </span>
                  )}
                </>
              )}
              {!playing && show.kind === "content" && blanked > 0 && <span>{t("imagesBlanked", { count: blanked })}</span>}
              {!playing && show.kind === "content" && blocks?.key === entryKey && blocks.changed && <span>{t("blocksChanged")}</span>}
            </p>
          </div>
          {pptx && notesOpen && (
            <aside aria-label={t("pptxNotes")}
              className="max-h-40 flex-none overflow-auto rounded-md border border-border p-3 text-sm @min-[1280px]/surface:max-h-none @min-[1280px]/surface:w-64 @min-[1280px]/surface:[contain:size]">
              <h3 className="mb-2 font-semibold">{t("pptxNotes")}</h3>
              <p key={slide.slug} className="whitespace-pre-wrap [overflow-wrap:anywhere]">
                {slide.notes?.trim() ? slide.notes : t("noPptxNotes")}
              </p>
            </aside>
          )}
        </div>
        <Thumbnails
          slides={slides}
          titles={titles}
          current={selected}
          contents={contents}
          drawn={drawn}
          comments={comments}
          chapters={chapters}
          slideSize={snapshot.slideShape ?? snapshot.slideSize}
          onPick={pick}
          className={thumbsPlaceClass({ trayOn, content })}
        />
        {trayOn && (
          <div className={trayCellClass(content)}>
            <Tray side={side} tellChat={ports.tellChat} openSignal={trayOpen + opened} onHeaderVisible={setHeaderVisible} />
          </div>
        )}
      </div>
    </div>
  )
}

/** Inline, the column beside the stage adds nothing to the row's height: it takes the row's and scrolls. */
const BESIDE_STAGE = "@min-[1024px]/surface:[contain:size]"

// The layout's class strings, shared by the panel and its placeholder (`SlidesPlaceholder`).
const PANEL = "@container/surface flex min-h-0 flex-1 flex-col"
const STAGE_COLUMN = "flex min-h-0 min-w-0 flex-col gap-2 @min-[1024px]/surface:col-start-2 @min-[1024px]/surface:row-start-1"
const KEYS_LINE = "flex flex-none flex-wrap items-center gap-x-3 gap-y-1 text-xs text-foreground-muted"
const KEYS_ITEM = "inline-flex items-center gap-1"

/** The panel's grid: the stage, the thumbnails beside it from 1024 px, the tray beside them from 1100 px. */
export function slidesGridClass({ trayOn, content }: { trayOn: boolean; content: boolean }): string {
  return `grid min-h-0 flex-1 grid-cols-[minmax(0,1fr)] gap-x-4 gap-y-2 px-5 py-3 @min-[1024px]/surface:grid-cols-[184px_minmax(0,1fr)] ${trayOn
    ? "@min-[1100px]/surface:grid-cols-[184px_minmax(0,1fr)_304px]" : ""} ${content ? "" : trayOn
    ? "grid-rows-[minmax(0,1fr)_auto_auto] @min-[1024px]/surface:grid-rows-[minmax(0,1fr)_auto] @min-[1100px]/surface:grid-rows-[minmax(0,1fr)]"
    : "grid-rows-[minmax(0,1fr)_auto] @min-[1024px]/surface:grid-rows-[minmax(0,1fr)]"}`
}

function thumbsPlaceClass({ trayOn, content }: { trayOn: boolean; content: boolean }): string {
  return `@min-[1024px]/surface:col-start-1 @min-[1024px]/surface:row-start-1 @min-[1024px]/surface:min-h-0 @min-[1024px]/surface:border-r @min-[1024px]/surface:border-border @min-[1024px]/surface:pr-2.5 ${trayOn ? "@min-[1024px]/surface:row-span-2 @min-[1100px]/surface:row-span-1" : ""} ${content ? BESIDE_STAGE : ""}`
}

function trayCellClass(content: boolean): string {
  return `flex min-h-0 min-w-0 flex-col @min-[1024px]/surface:col-start-2 @min-[1024px]/surface:row-start-2 @min-[1100px]/surface:col-start-3 @min-[1100px]/surface:row-start-1 ${content ? "@min-[1100px]/surface:[contain:size]" : ""}`
}

/**
 * Inline, before the Slides panel stands in the surface's cell (no deck yet, or a deck without
 * slides): the panel's layout with nothing in it, drawn from the same class strings, so the view
 * is as tall before the deck as with it (§6.8). The stage row, a slide's box, the keys' line, a
 * thumbnail and, with `tray`, the idle tray's row (before the deck the tray is assumed: a
 * writable deck has one).
 */
export function SlidesPlaceholder({ size, tray }: { size: { width: number; height: number } | null; tray: boolean }) {
  const t = useTranslations("deckSurface.slides")
  const shape = size ? `${size.width} / ${size.height}` : "16 / 9"
  return (
    <div aria-hidden="true" className={`invisible ${PANEL}`}>
      <div className={slidesGridClass({ trayOn: tray, content: true })}>
        <div className={STAGE_COLUMN}>
          <div className={STAGE_ROW}><span className={ARROW} /></div>
          <div className="mx-auto w-full max-w-[1280px]" style={{ aspectRatio: shape }} />
          <p className={KEYS_LINE}>
            <span className={KEYS_ITEM}><kbd className={KEY} />{t("keySlide")}</span>
          </p>
        </div>
        <div className={`${THUMBS} ${thumbsPlaceClass({ trayOn: tray, content: true })}`}>
          <p className={THUMBS_COUNT}>{t("count", { count: 1 })}</p>
          <div className={THUMBS_LIST}>
            <span className={THUMB}>
              <span className="block" style={{ aspectRatio: shape }} />
              <span className={THUMB_LABEL}>{t("position", { number: 1, total: 1 })}</span>
            </span>
          </div>
        </div>
        {tray && <div className={trayCellClass(true)}><div className="min-h-10 flex-none" /></div>}
      </div>
    </div>
  )
}

const KEY = "inline-flex h-4 min-w-4 items-center justify-center rounded border border-border-hover px-1 font-mono text-[11px] leading-none"
