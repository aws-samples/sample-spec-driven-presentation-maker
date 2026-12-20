// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * SlideCarousel — the deck page's preview: the deck's title row and tabs (brief, art direction,
 * outline, slides), and the tab's content. It stands in for the deck surface's root until there
 * is one (design PR 5): it holds the surface's notice, the comment tool's state, the tab, the
 * selected slide, and the slide asked for from outside (`reveal`), and tells the page what it
 * shows (`onState`).
 *
 * The Slides tab is the surface's `SlidesPanel` (one slide and its thumbnails), with the deck's
 * operations in the header (`Operations`, from `ports.operations`). A deck without a slide to
 * show yet has the waiting animation instead.
 *
 * Outline tab: the surface's outline panel; its store (`OutlineProvider`, with the `saveOutline`,
 * `tellChat` and `storage` ports) sits here, under the notice, so edits outlive a change of tab.
 * While it has unsent edits, leaving the page asks first.
 *
 * Comment tool (with the `submitComments` and `tellChat` ports): the stage's button, C, the
 * slide's hover button; frames are drawn on the stage and sent from the tray beside or under
 * it. Without those ports nothing of this renders.
 */

"use client"

import { useCallback, useEffect, useImperativeHandle, useMemo, useRef, useState, type Ref } from "react"
import { Layers, MessageSquare } from "lucide-react"
import { useTranslations } from "next-intl"
import type { SpecFiles } from "@/services/deckService"
import { SpecStepNav, SpecMarkdownPreview } from "@/components/deck/SpecStepNav"
import type { SpecTab } from "@/components/deck/SpecStepNav"
import { ScriptWarningBadge } from "@/components/deck/ScriptWarningBadge"
import { AGENT_WAIT_COLORS } from "@/components/deck/SpecWaiting"
import { useLeaveGuard } from "@/components/deck/useLeaveGuard"
import {
  ArtPanel, BriefPanel, NoticeProvider, Operations, OutlineProvider, ReviewCommentCard, ReviewKeyboard, ReviewProvider, SlidesPanel, initialSlide, keptSlide, useNotice, useReview, useSurfaceLayout,
  type DeckPorts, type DeckSnapshot, type DeckSurfaceHandle, type SlideStamp, type SurfaceState,
} from "@/deck-surface"

interface SlideCarouselProps {
  /** The deck as the surface reads it; null while there is none. */
  snapshot: DeckSnapshot | null
  /** What the surface may do for this deck and reader (`useDeckSurfacePorts`). */
  ports: DeckPorts | null
  deckId?: string
  deckName?: string
  /** A PPTX is being made: the waiting animation. */
  isLoading?: boolean
  /** The agent is working: comments wait to be sent. */
  agentBusy?: boolean
  /** A slide to show, asked for from outside (a search result); each `seq` takes effect once. */
  reveal?: { slug: string; seq: number }
  /** Called once when that `seq` was handled (shown, or dropped for a slug the deck does not have). */
  onRevealed?: (seq: number) => void
  /** What is shown: the tab, the slide, the comments not sent yet. */
  onState?: (state: SurfaceState) => void
  ref?: Ref<DeckSurfaceHandle>
  /** Optional header actions (e.g. visibility toggle, share button). */
  headerActions?: React.ReactNode
  /** Reopen the closed chat sheet (desktop); omit while it is open. */
  onOpenChat?: () => void
  /** Spec files for the deck (null values = not yet created). */
  specs?: SpecFiles | null
  /** Workflow phase detected from tool calls — drives spec tab auto-switch. */
  workflowPhase?: string | null
}

const HEADER_BUTTON = "inline-flex items-center gap-1.5 text-xs text-muted-foreground hover:text-foreground px-3 py-1.5 rounded-md hover:bg-accent transition-colors"
const NO_SLIDES: SlideStamp[] = []
const NO_PORTS: Pick<DeckPorts, "saveOutline" | "tellChat" | "storage"> = {}

export function SlideCarousel({ ref, ...props }: SlideCarouselProps) {
  // The root stands in for the deck surface's root until there is one: the surface's notices
  // are drawn inside it, at its bottom edge (NoticeProvider adds nothing until there is one),
  // and it says whether it is wide enough to read as a page (`data-layout`).
  const root = useRef<HTMLDivElement>(null)
  const layout = useSurfaceLayout(root)
  return (
    <div ref={root} data-deck-surface="" data-layout={layout} className="group/surface @container/surface h-full flex flex-col">
      <NoticeProvider>
        <Carousel {...props} handle={ref} />
      </NoticeProvider>
    </div>
  )
}

/** What the comment tool's state means for the carousel, from inside its provider. */
function ReviewWatch({ onToolOn, onUnsent }: { onToolOn(): void; onUnsent(count: number): void }) {
  const review = useReview()
  const toolOn = !!review?.enabled && review.slugs.length > 0 && review.toolOn
  const unsent = review?.enabled ? review.readyDrafts.length : 0
  // Turning the comment tool on shows the slides, where frames are drawn (R1.5).
  const prevToolOn = useRef(false)
  useEffect(() => {
    if (toolOn && !prevToolOn.current) onToolOn()
    prevToolOn.current = toolOn
  }, [toolOn, onToolOn])
  useEffect(() => { onUnsent(unsent) }, [unsent, onUnsent])
  return null
}

function Carousel({
  snapshot, ports, deckId, deckName, isLoading, agentBusy = false, reveal, onRevealed, onState, handle, headerActions, onOpenChat, specs, workflowPhase,
}: Omit<SlideCarouselProps, "ref"> & { handle?: Ref<DeckSurfaceHandle> }) {
  const t = useTranslations("carousel")
  const notify = useNotice()
  const [outlineDirty, setOutlineDirty] = useState(false)
  useLeaveGuard(outlineDirty)
  const slides = snapshot?.slides ?? NO_SLIDES
  const isHtml = snapshot?.format === "html"
  const shownCount = slides.filter((s) => s.stamp !== null).length
  const reviewSlugKey = slides.filter((s) => s.stamp !== null).map((s) => s.slug).join(" ")
  const reviewSlugs = useMemo(() => (reviewSlugKey ? reviewSlugKey.split(" ") : []), [reviewSlugKey])
  const reviewOn = !!snapshot && !!ports?.submitComments && !!ports.tellChat && shownCount > 0
  const panel = !!snapshot && !!ports && (shownCount > 0 || !!snapshot.htmlDeck)

  /* ── Spec tab state + auto-focus ── */
  const [specTab, setSpecTab] = useState<SpecTab>("brief")
  const prevSpecsRef = useRef<SpecFiles | null | undefined>(null)

  /**
   * Auto-focus: when a spec file transitions from null to non-null,
   * switch to that tab. Priority: brief → artDirection → outline (workflow order).
   * When slides appear (0 → 1+), switch to slides tab.
   */
  useEffect(() => {
    const prev = prevSpecsRef.current
    prevSpecsRef.current = specs
    if (!prev || !specs) return

    const order: (keyof SpecFiles)[] = ["brief", "artDirection", "outline"]
    for (const key of order) {
      if (prev[key] == null && specs[key] != null) {
        setSpecTab(key)
        return
      }
    }
  }, [specs])

  // Switch tab when workflow phase is detected from tool calls
  useEffect(() => {
    if (workflowPhase && ["brief", "outline", "artDirection", "slides"].includes(workflowPhase)) {
      setSpecTab(workflowPhase as SpecTab)
    }
  }, [workflowPhase])

  const prevSlideCountRef = useRef(shownCount)
  useEffect(() => {
    const prevCount = prevSlideCountRef.current
    prevSlideCountRef.current = shownCount
    if (prevCount === 0 && shownCount > 0) setSpecTab("slides")
  }, [shownCount])

  const showSlides = useCallback(() => setSpecTab("slides"), [])

  /* ── The selected slide: the first one, then kept through new readings ── */
  const [selected, setSelected] = useState<string | null>(null)
  const [seen, setSeen] = useState<{ deckId: string | null; slides: SlideStamp[] }>({ deckId: null, slides: NO_SLIDES })
  const openDeck = snapshot?.deckId ?? null
  if (seen.deckId !== openDeck || seen.slides !== slides) {
    const sameDeck = seen.deckId === openDeck
    setSeen({ deckId: openDeck, slides })
    const next = (sameDeck ? keptSlide(seen.slides, slides, selected) : null) ?? initialSlide(slides)
    if (next !== selected) setSelected(next)
  }

  /* ── A slide asked for from outside: once per seq, once the deck is read ── */
  const handledReveal = useRef<number | null>(null)
  const [revealed, setRevealed] = useState(0)
  const revealSlug = reveal?.slug
  const revealSeq = reveal?.seq
  useEffect(() => {
    if (revealSeq === undefined || revealSlug === undefined || !snapshot || handledReveal.current === revealSeq) return
    handledReveal.current = revealSeq
    if (snapshot.slides.some((s) => s.slug === revealSlug)) {
      setSpecTab("slides")
      setSelected(revealSlug)
      setRevealed((n) => n + 1)
    }
    onRevealed?.(revealSeq)
  }, [revealSlug, revealSeq, snapshot, onRevealed])

  /* ── The comment tool: a comment chosen in the tray brings its slide; the tray opens on request ── */
  const showSlide = useCallback((slug: string) => {
    setSpecTab("slides")
    setSelected(slug)
  }, [])
  const [trayOpen, setTrayOpen] = useState(0)

  /* ── What is shown, for the page ── */
  const [unsentComments, setUnsentComments] = useState(0)
  const reported = useRef<string | null>(null)
  useEffect(() => {
    const state: SurfaceState = { tab: specTab, slide: selected, unsentComments, outlineDirty, dragging: false }
    const key = JSON.stringify(state)
    if (reported.current === key) return
    reported.current = key
    onState?.(state)
  }, [specTab, selected, unsentComments, outlineDirty, onState])

  useImperativeHandle(handle, () => ({
    showComments: () => {
      setSpecTab("slides")
      setTrayOpen((n) => n + 1)
    },
  }), [])

  // Use the shared five agent identity colors for waiting animations.
  const WAIT_COLORS = AGENT_WAIT_COLORS.map((c) => c.css)

  /**
   * Render the empty-slides placeholder (loading animation or static message).
   *
   * @returns JSX element for the empty slides state
   */
  function renderSlidesEmpty(): React.ReactNode {
    if (isLoading) {
      return (
        <div className="flex-1 flex flex-col items-center justify-center text-center px-6">
          <div className="build-waiting flex flex-col items-center gap-6">
            <div className="relative" style={{ width: 200, height: 80 }}>
              {[0, 1, 2, 3].map((i) => (
                <div
                  key={i}
                  className="build-card absolute rounded-lg overflow-hidden"
                  style={{
                    width: 72,
                    height: 48,
                    left: i * 34,
                    bottom: 0,
                    border: `1.5px solid ${WAIT_COLORS[i]}`,
                    "--card-color": WAIT_COLORS[i],
                    animation: `build-develop 2.8s ease-in-out ${i * 0.3}s infinite, build-glow-pulse 2.8s ease-in-out ${i * 0.3}s infinite`,
                  } as React.CSSProperties}
                >
                  <div
                    className="build-shimmer-el absolute inset-0"
                    style={{
                      background: `linear-gradient(90deg, transparent, color-mix(in oklab, ${WAIT_COLORS[i]} 25%, transparent), transparent)`,
                      opacity: 0.35,
                      animation: `build-shimmer 2.8s ease-in-out ${i * 0.3}s infinite`,
                    }}
                  />
                </div>
              ))}
            </div>
            <div>
              <p className="text-sm font-medium text-foreground">{t("buildingSlides")}</p>
              <p className="text-xs text-foreground-secondary mt-1">{t("buildingHint")}</p>
            </div>
            <div className="w-48 h-1.5 rounded-full bg-foreground/[0.06] overflow-hidden">
              <div
                className="h-full rounded-full"
                style={{
                  background: `linear-gradient(90deg, ${WAIT_COLORS[0]}, ${WAIT_COLORS[1]})`,
                  animation: "progress-sweep 2.5s ease-in-out infinite",
                }}
              />
            </div>
          </div>
        </div>
      )
    }
    return (
      <div className="flex-1 flex flex-col items-center justify-center text-center px-6">
        {workflowPhase === "slides" ? (
          <div className="compose-waiting flex flex-col items-center gap-6">
            <div className="relative" style={{ width: 160, height: 100 }}>
              {[0, 1, 2, 3].map((i) => {
                const color = WAIT_COLORS[i]
                return (
                  <div
                    key={i}
                    className="compose-card absolute left-1/2 rounded-lg overflow-hidden"
                    style={{
                      width: 80,
                      height: 50,
                      bottom: i * 5,
                      "--fan-r": `${(i - 1.5) * 8}deg`,
                      border: `1.5px solid ${color}`,
                      background: `oklch(0.14 0.01 260 / ${0.8 - i * 0.1})`,
                      boxShadow: `0 0 12px color-mix(in oklab, ${color} 19%, transparent)`,
                      animation: `compose-fan 2.4s ease-in-out ${i * 0.15}s infinite`,
                    } as React.CSSProperties}
                  >
                    {/* Inner content lines */}
                    <div className="p-1.5 flex flex-col gap-1">
                      {[0, 1, 2].map((j) => (
                        <div
                          key={j}
                          className="h-[2.5px] rounded-full"
                          style={{
                            width: `${70 - j * 15}%`,
                            background: color,
                            opacity: 0.3,
                            animation: `compose-inner-line 2.4s ease-in-out ${i * 0.15 + j * 0.2}s infinite`,
                          }}
                        />
                      ))}
                    </div>
                  </div>
                )
              })}
            </div>
            <p className="text-sm text-muted-foreground">{t("composing")}</p>
          </div>
        ) : (
          <>
            <div className="w-14 h-14 rounded-2xl bg-muted flex items-center justify-center mb-4 text-muted-foreground/40">
              <Layers className="h-7 w-7" />
            </div>
            <p className="text-sm text-muted-foreground">{t(isHtml ? "htmlPreviewsPlaceholder" : "previewsPlaceholder")}</p>
          </>
        )}
      </div>
    )
  }

  return (
    <OutlineProvider deckId={deckId ?? null} outline={specs?.outline ?? null} ports={ports ?? NO_PORTS} agentBusy={agentBusy} onDirtyChange={setOutlineDirty}>
    <ReviewProvider
      deckId={snapshot?.deckId ?? null}
      slugs={reviewSlugs}
      slideSize={snapshot?.slideSize}
      enabled={!!snapshot && !!ports?.tellChat}
      agentBusy={agentBusy}
      onReveal={showSlide}
      createRequest={ports?.submitComments}
      storage={ports?.storage}
      notify={notify}
    >
      <ReviewWatch onToolOn={showSlides} onUnsent={setUnsentComments} />
      {/* Workspace bar: the deck, its phases, and the Slides tools — one row, wrapping when narrow */}
      <div className="@container flex-none flex flex-wrap items-center gap-x-4 gap-y-1 px-5 py-2 border-b border-border/40">
        <div className="flex min-w-0 items-center gap-2">
          <div className="min-w-0">
            <div className="flex items-center gap-2">
              <h2 className="text-[15px] font-semibold tracking-[-0.02em] truncate max-w-[240px]" title={deckName}>
                {snapshot?.title ?? t("preview")}
              </h2>
              {isHtml && (
                <span
                  className="shrink-0 rounded border border-border px-1.5 py-px text-[11px] font-medium text-foreground-secondary"
                  title={t("formatBadgeTitle")}
                >
                  {t("formatHtml")}
                </span>
              )}
            </div>
            <p className="text-xs text-muted-foreground whitespace-nowrap">
              {t("slideCount", { count: shownCount })}
              {snapshot?.owner && <span> · {t("byOwner", { owner: snapshot.owner })}</span>}
            </p>
          </div>
          {headerActions}
        </div>
        <SpecStepNav
          specs={specs}
          activeTab={specTab}
          onTabChange={setSpecTab}
          slideCount={shownCount}
        />
        {specTab === "slides" && snapshot && (
          <div className="ml-auto flex items-center gap-1">
            {snapshot.scriptWarnings.length > 0 && <ScriptWarningBadge warnings={snapshot.scriptWarnings} />}
            <Operations operations={ports?.operations} format={snapshot.format} />
          </div>
        )}
        {onOpenChat && (
          <button
            onClick={onOpenChat}
            className={`${HEADER_BUTTON} ${specTab === "slides" && snapshot ? "" : "ml-auto"}`}
            aria-label={t("openChat")}
            title={t("openChat")}
          >
            <MessageSquare className="h-3.5 w-3.5" />
            <span className="@max-5xl:sr-only">{t("chat")}</span>
          </button>
        )}
      </div>

      {reviewOn && specTab === "slides" && (
        <>
          <ReviewKeyboard />
          <ReviewCommentCard />
        </>
      )}

      {/* Content area: the Slides panel stays mounted (hidden) under the other tabs, so the
          selected slide, the player and what was drawn outlive a change of tab. */}
      {panel && (
        <SlidesPanel
          key={snapshot!.deckId}
          snapshot={snapshot!}
          ports={ports!}
          active={specTab === "slides"}
          selected={selected}
          onSelect={setSelected}
          revealed={revealed}
          trayOpen={trayOpen}
        />
      )}
      {/* The Art direction panel also stays mounted under the other tabs: what it read (the
          styles, the templates) is kept while the deck is open. */}
      {(snapshot || specTab === "artDirection") && (
        <ArtPanel key={`art:${snapshot?.deckId ?? ""}`} snapshot={snapshot} ports={ports} busy={agentBusy} active={specTab === "artDirection"} />
      )}
      {specTab === "slides" ? (
        !panel && renderSlidesEmpty()
      ) : specTab === "brief" ? (
        <BriefPanel brief={snapshot?.brief ?? null} approved={snapshot?.outline != null} busy={agentBusy} openLink={ports?.openLink} />
      ) : specTab === "outline" ? (
        <SpecMarkdownPreview content={specs?.outline ?? null} />
      ) : null}
    </ReviewProvider>
    </OutlineProvider>
  )
}
