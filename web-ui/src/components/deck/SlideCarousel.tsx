// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * SlideCarousel — Vertical scroll layout for slide PNG previews with spec step navigation.
 * Shows all slides stacked vertically with PPTX download (cloud: a menu with or without
 * speaker notes) and folder open links.
 * Features a polished loading animation during PPTX generation.
 * Integrates SpecStepNav for viewing brief/outline/art-direction content.
 *
 * HTML decks (outputFormat "html"): the full view is the sandboxed in-app player
 * (HtmlDeckPlayer), the grid shows `preview/<slug>.html` thumbnails, and the
 * header carries a read-only "HTML" badge with Present / PDF / Download (cloud)
 * or Open (local) instead of the PPTX button.
 *
 * Comment tool (inside a ReviewProvider that is enabled): header toggle, C key, slide-hover
 * button; frames are drawn on the full view. While the tool is on, HTML decks show the stacked
 * static previews instead of the player so every slide can carry frames. Without a provider
 * nothing of this renders.
 */

"use client"

import { useState, useEffect, useRef, useCallback, useMemo } from "react"
import { AnimatePresence, motion } from "motion/react"
import { SlidePreview, downloadDeckPptx, fetchHtmlUrl } from "@/services/deckService"
import { openInOs } from "@/services/localService"
import type { ScriptWarning, SpecFiles } from "@/services/deckService"
import { Download, ExternalLink, Layers, LayoutGrid, MessageSquare, Presentation, Printer, Rows3, FolderOpen, FileText } from "lucide-react"
import { usePreferences } from "@/hooks/usePreferences"
import { SpecStepNav, SpecMarkdownPreview } from "@/components/deck/SpecStepNav"
import type { SpecTab } from "@/components/deck/SpecStepNav"
import { deckDisplay } from "@/lib/deckTitle"
import { SlideThumbnail } from "@/components/deck/SlideThumbnail"
import { AnimatedSlidePreview } from "@/components/deck/AnimatedSlidePreview"
import { HtmlDeckPlayer, type HtmlPlayerSlide } from "@/components/deck/HtmlDeckPlayer"
import { ScriptWarningBadge } from "@/components/deck/ScriptWarningBadge"
import { DeckDefs, type DeckDefsStatus } from "@/components/deck/DeckDefs"
import { useFollowScroll } from "@/components/deck/useFollowScroll"
import { IS_LOCAL } from "@/lib/mode"
import { previewIdentity } from "@/lib/preview"
import { notifyError } from "@/lib/errors"
import { presentPath } from "@/lib/present"
import { useTranslations } from "next-intl"
import { AGENT_WAIT_COLORS } from "@/components/deck/SpecWaiting"
import {
  NoticeProvider, ReviewCommentCard, ReviewKeyboard, ReviewSlideCta, ReviewSlideLayer, ReviewToolButton, ReviewToolHint, useReview,
  type NoticeHandle,
} from "@/deck-surface"
import { ChapterBand, OutlineProvider, slideChapters } from "@/deck-surface"
import type { DeckSurfacePorts } from "@/components/deck/useDeckSurfacePorts"
import { useLeaveGuard } from "@/components/deck/useLeaveGuard"
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from "@/components/ui/dropdown-menu"


/**
 * One slide card in either view. `layoutId` is shared across grid and full view
 * so toggling the view (or clicking a thumbnail) morphs the card into place;
 * `layout` lets neighbours slide when a slide is inserted or removed.
 */
const CARD_SPRING = { type: "spring", stiffness: 500, damping: 40, mass: 0.8 } as const
function SlideCard({ slug, children, className, reviewSlide }: { slug: string; children: React.ReactNode; className?: string; reviewSlide?: boolean }) {
  return (
    <motion.div
      layout
      layoutId={`slide-${slug}`}
      data-review-slide={reviewSlide ? slug : undefined}
      initial={{ opacity: 0, y: 8 }}
      animate={{ opacity: 1, y: 0 }}
      exit={{ opacity: 0, scale: 0.98, transition: { duration: 0.18 } }}
      transition={{ layout: CARD_SPRING, opacity: { duration: 0.24 }, y: CARD_SPRING }}
      className={className}
    >
      {children}
    </motion.div>
  )
}

interface SlideCarouselProps {
  slides: SlidePreview[]
  defsUrl?: string | null
  deckId?: string
  deckName?: string
  pptxUrl?: string | null
  isLoading?: boolean
  onSlideClick?: (pageNumber: number) => void
  /** Slide ID to scroll to on mount (from search result navigation). */
  scrollToSlide?: string
  /** Callback to clear scrollToSlide after scrolling. */
  onScrollComplete?: () => void
  /** Optional header actions (e.g. visibility toggle, share button). */
  headerActions?: React.ReactNode
  /** Reopen the closed chat sheet (desktop); omit while it is open. */
  onOpenChat?: () => void
  /** Owner alias to display. */
  ownerAlias?: string
  /** Spec files for the deck (null values = not yet created). */
  specs?: SpecFiles | null
  /** Workflow phase detected from tool calls — drives spec tab auto-switch. */
  workflowPhase?: string | null
  /** Callback when user selects a style inline. */
  onStyleSelect?: (name: string) => void
  /** Callback when user selects a template inline. */
  onTemplateSelect?: (name: string) => void
  /** Confirmed template from deck.json (raw value, e.g. "corporate.pptx"). */
  currentTemplate?: string | null
  /** Cognito ID token for style API calls. */
  idToken?: string
  /** deck.json outputFormat; missing means PPTX. */
  outputFormat?: "pptx" | "html"
  /** HTML decks: in-app view URL of output.html (null until built). */
  htmlUrl?: string | null
  /** HTML decks: canvas size in CSS px. */
  slideSize?: { width: number; height: number }
  /** HTML decks (cloud): slides whose script can send data outside the deck. */
  scriptWarnings?: ScriptWarning[]
  /** PPTX decks: how the stored PPTX holds its speaker notes; "markdown" disables the download with notes. */
  speakerNotes?: "pptx" | "markdown"
  /** The deck surface's notice, for a caller above this component (the comment tool's provider). */
  noticeRef?: React.Ref<NoticeHandle>
  /** What the deck surface may do here (useDeckSurfacePorts); the outline is read-only without them. */
  ports?: DeckSurfacePorts
  /** The agent is working: the outline's edits wait to be sent. */
  agentBusy?: boolean
}

const NO_PORTS: DeckSurfacePorts = {}

const HEADER_BUTTON = "inline-flex items-center gap-1.5 text-xs text-muted-foreground hover:text-foreground px-3 py-1.5 rounded-md hover:bg-accent transition-colors"

export function SlideCarousel({ slides, defsUrl, deckId, deckName, pptxUrl, isLoading, onSlideClick, scrollToSlide, onScrollComplete, headerActions, onOpenChat, ownerAlias, specs, workflowPhase, onStyleSelect, onTemplateSelect, currentTemplate, idToken, outputFormat, htmlUrl, slideSize, scriptWarnings, speakerNotes, noticeRef, ports, agentBusy }: SlideCarouselProps) {
  const t = useTranslations("carousel")
  const [outlineDirty, setOutlineDirty] = useState(false)
  useLeaveGuard(outlineDirty)
  // Grid thumbnails carry their chapter's colour, from the saved outline.
  const chapters = useMemo(() => slideChapters(specs?.outline ?? null), [specs?.outline])
  const isHtml = outputFormat === "html"
  const slidesWithPreview = slides.filter((s) => s.previewUrl || s.composeUrl)
  const slugs = slides.map(s => s.slug)
  if (new Set(slugs).size !== slugs.length) console.warn("[SlideCarousel] duplicate slugs:", slugs)
  // Check compose URL duplicates across different slugs
  const urlBySlug: Record<string,string> = {}
  const dupUrls: string[] = []
  for (const s of slidesWithPreview) {
    const u = s.composeUrl?.split("?")[0] || ""
    if (u && Object.values(urlBySlug).includes(u)) dupUrls.push(`${s.slug}→${u}`)
    if (u) urlBySlug[s.slug] = u
  }
  if (dupUrls.length) console.warn("[SlideCarousel] same composeUrl used for multiple slides:", dupUrls, urlBySlug)
  const { viewMode, setViewMode } = usePreferences()
  const review = useReview()
  const reviewOn = !!review?.enabled && slidesWithPreview.length > 0
  const [playerHover, setPlayerHover] = useState(false)
  const toolOn = reviewOn && !!review?.toolOn
  const [scrollElement, setScrollElement] = useState<HTMLDivElement | null>(null)
  const followChangedSlide = useFollowScroll(scrollElement)
  const [defsState, setDefsState] = useState<{ url: string; status: DeckDefsStatus }>({
    url: defsUrl || "",
    status: "loading",
  })
  const handleDefsStatus = useCallback((status: DeckDefsStatus) => {
    setDefsState({ url: defsUrl || "", status })
  }, [defsUrl])
  const deckDefsReady = Boolean(defsUrl && defsState.url === defsUrl && defsState.status === "loaded")

  /* ── Aspect ratio reported by the first child (deck is uniform) ── */
  const [deckAr, setDeckAr] = useState(16 / 9)
  const arReported = useRef(false)
  const handleAspectRatio = useCallback((ratio: number) => {
    if (!arReported.current && ratio > 0) {
      arReported.current = true
      setDeckAr(ratio)
    }
  }, [])

  /* ── Compose update detection → auto-scroll to changed slide ── */
  const prevComposeKeys = useRef<Map<string, string>>(new Map())
  const hadSlidesOnMount = useRef(slides.length > 0)
  const [firstComposeSeen, setFirstComposeSeen] = useState(false)
  const [knownComposeUrls, setKnownComposeUrls] = useState<Map<string, string>>(new Map())

  useEffect(() => {
    let latestChangedSlug: string | null = null
    for (const slide of slides) {
      const key = slide.composeUrl || ""
      const prev = prevComposeKeys.current.get(slide.slug) || ""
      if (key && prev && key !== prev) latestChangedSlug = slide.slug
      if (key && !prev && firstComposeSeen) latestChangedSlug = slide.slug
      if (key) prevComposeKeys.current.set(slide.slug, key)
    }
    // Mark first compose seen (skip animation for existing decks)
    if (!firstComposeSeen && slides.some(s => s.composeUrl)) {
      if (hadSlidesOnMount.current) {
        // Existing deck: suppress animation for this first batch
        latestChangedSlug = null
      }
      setFirstComposeSeen(true)
    }
    if (latestChangedSlug) followChangedSlide(latestChangedSlug)
    setKnownComposeUrls(new Map(prevComposeKeys.current))
  // firstComposeSeen intentionally describes the previous batch while this effect detects transitions.
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [slides, followChangedSlide])

  /* ── Slide update detection for glow highlight ── */
  const prevUrlKeys = useRef<Map<string, string>>(new Map())
  const [updatedIds, setUpdatedIds] = useState<Set<string>>(new Set())

  useEffect(() => {
    const newUpdated = new Set<string>()
    for (const slide of slides) {
      const newKey = slide.previewUrl ? previewIdentity(slide.previewUrl) : ""
      const prevKey = prevUrlKeys.current.get(slide.slug) || ""
      if (prevKey && newKey && newKey !== prevKey) {
        newUpdated.add(slide.slug)
      }
      if (newKey) prevUrlKeys.current.set(slide.slug, newKey)
    }
    if (newUpdated.size > 0) {
      setUpdatedIds(newUpdated)
      const timer = setTimeout(() => setUpdatedIds(new Set()), 1500)
      return () => clearTimeout(timer)
    }
  }, [slides])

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

  const prevSlideCountRef = useRef(slides.length)
  useEffect(() => {
    const prevCount = prevSlideCountRef.current
    prevSlideCountRef.current = slides.length
    if (prevCount === 0 && slides.length > 0) {
      setSpecTab("slides")
    }
  }, [slides.length])

  // Turning the comment tool on shows the slides in the full view, where frames are drawn (R1.5).
  const prevToolOn = useRef(false)
  useEffect(() => {
    if (toolOn && !prevToolOn.current) {
      setSpecTab("slides")
      if (viewMode === "grid") setViewMode("full")
    }
    prevToolOn.current = toolOn
  }, [toolOn, viewMode, setViewMode])

  // Grid thumbnail click: switch to full view and land on that slide once the
  // shared-layout morph has run.
  const [focusSlug, setFocusSlug] = useState<string | null>(null)
  // HTML decks show one player instead of stacked slides: it is told which slide
  // to open (index as numbered on the thumbnails).
  const [playerSlide, setPlayerSlide] = useState<HtmlPlayerSlide | null>(null)
  const previewSlugKey = slidesWithPreview.map((s) => s.slug).join(" ")
  const showInPlayer = useCallback((slug: string): boolean => {
    const index = previewSlugKey.split(" ").indexOf(slug)
    if (index < 0) return false
    setPlayerSlide((prev) => ({ index, seq: (prev?.seq ?? 0) + 1 }))
    return true
  }, [previewSlugKey])
  const openSlideInFullView = useCallback((slug: string) => {
    if (isHtml) showInPlayer(slug)
    else setFocusSlug(slug)
    setViewMode("full")
  }, [isHtml, showInPlayer, setViewMode])
  useEffect(() => {
    if (!focusSlug || viewMode !== "full" || !scrollElement) return
    const el = scrollElement.querySelector(`[data-slide-id="${focusSlug}"]`)
    const timer = setTimeout(() => {
      el?.scrollIntoView({ behavior: "smooth", block: "center" })
      setFocusSlug(null)
    }, 420)
    return () => clearTimeout(timer)
  }, [focusSlug, viewMode, scrollElement])

  // Scroll to target slide when navigating from search results
  useEffect(() => {
    if (!scrollToSlide || !scrollElement) return
    if (isHtml && viewMode === "full" && htmlUrl) {
      const slug = scrollToSlide
      const timer = setTimeout(() => { if (showInPlayer(slug)) onScrollComplete?.() }, 0)
      return () => clearTimeout(timer)
    }
    const el = scrollElement.querySelector(`[data-slide-id="${scrollToSlide}"]`)
    if (el) {
      setTimeout(() => {
        el.scrollIntoView({ behavior: "smooth", block: "center" })
        onScrollComplete?.()
      }, 300)
    }
  }, [scrollToSlide, slidesWithPreview.length, onScrollComplete, scrollElement, isHtml, viewMode, htmlUrl, showInPlayer])

  /** Local: open deck directory in Finder/Explorer */
  async function handleFolderOpen() {
    if (!deckId || !IS_LOCAL) return
    openInOs(deckId).catch((err) => notifyError(t("errorOpenFolder"), err, { retry: handleFolderOpen }))
  }

  /** Local: open output.pptx with default app */
  async function handlePptxOpen() {
    if (!deckId || !IS_LOCAL) return
    openInOs(deckId, "output.pptx").catch((err) => notifyError(t("errorOpenPptx"), err, { retry: handlePptxOpen }))
  }

  /** Cloud: download the PPTX with or without speaker notes (a fresh signed URL each time). */
  async function handlePptxDownload(withNotes: boolean) {
    if (!deckId || IS_LOCAL) return
    downloadDeckPptx(deckId, idToken ?? "", { withNotes })
      .catch((err) => notifyError(t("errorDownloadPptx"), err, { retry: () => void handlePptxDownload(withNotes) }))
  }

  /**
   * HTML decks, cloud: Present opens the Present page in a new tab. It is a Web UI page
   * behind the same sign-in, which fetches the deck's URL itself: no link to the deck leaves
   * the app.
   */
  function handleHtmlPresent() {
    if (!deckId || IS_LOCAL) return
    window.open(presentPath(deckId), "_blank", "noopener")
  }

  /**
   * HTML decks, cloud: open the print view in a new tab, to print it to a PDF. The tab opens
   * synchronously inside the click (popup blockers), drops its opener, then navigates to the
   * 15-minute presigned URL once it arrives.
   */
  async function handleHtmlPdf() {
    if (!deckId || IS_LOCAL) return
    const tab = window.open("about:blank", "_blank")
    if (tab) tab.opener = null
    try {
      const { url } = await fetchHtmlUrl(deckId, "print", idToken ?? "")
      const target = `${url}#print-pdf`
      if (tab) tab.location.replace(target)
      else window.open(target, "_blank", "noopener,noreferrer")
    } catch (err) {
      tab?.close()
      notifyError(t("errorPdf"), err, { retry: () => void handleHtmlPdf() })
    }
  }

  /** HTML decks, cloud: download output.html (the presigned URL is an attachment). */
  async function handleHtmlDownload() {
    if (!deckId || IS_LOCAL) return
    try {
      const { url } = await fetchHtmlUrl(deckId, "download", idToken ?? "")
      window.location.assign(url)
    } catch (err) {
      notifyError(t("errorDownloadHtml"), err, { retry: () => void handleHtmlDownload() })
    }
  }

  /** HTML decks, local: open output.html in the default browser. */
  async function handleHtmlOpen() {
    if (!deckId || !IS_LOCAL) return
    try {
      await openInOs(deckId, "output.html")
    } catch (err) {
      notifyError(t("errorOpenHtml"), err, { retry: handleHtmlOpen })
    }
  }

  /**
   * Render the empty-slides placeholder (loading animation or static message).
   *
   * @returns JSX element for the empty slides state
   */
  // Use the shared five agent identity colors for waiting animations.
  const WAIT_COLORS = AGENT_WAIT_COLORS.map((c) => c.css)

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

  /**
   * Render the slides content (grid or full view).
   *
   * @returns JSX element for the slides view
   */
  function renderSlidesContent(): React.ReactNode {
    if (isHtml && viewMode === "full" && htmlUrl && !toolOn) {
      // The deck iframe hides the pointer from the page: the pane around it tracks the hover
      // that shows the slide's "Comment" button.
      return (
        <div
          ref={setScrollElement}
          data-slide-scroller
          className="flex-1 overflow-y-auto px-6 py-6"
          onMouseEnter={reviewOn ? () => setPlayerHover(true) : undefined}
          onMouseLeave={reviewOn ? () => setPlayerHover(false) : undefined}
        >
          <HtmlDeckPlayer
            htmlUrl={htmlUrl}
            slideSize={slideSize}
            deckName={deckName}
            slide={playerSlide}
            overlay={reviewOn ? <ReviewSlideCta onClick={() => review?.setToolOn(true)} /> : undefined}
            hovered={reviewOn && playerHover}
          />
        </div>
      )
    }
    if (slidesWithPreview.length === 0) return renderSlidesEmpty()

    return (
      <div ref={setScrollElement} data-slide-scroller className={`flex-1 overflow-y-auto px-6 py-6 transition-shadow duration-200 ${toolOn ? "review-tooling" : ""}`}>
        {toolOn && !review?.hintSeen && <ReviewToolHint />}
        {viewMode === "grid" ? (
          <div className="grid grid-cols-2 xl:grid-cols-3 gap-3">
            <AnimatePresence initial={false}>
              {slidesWithPreview.map((slide, i) => (
                <SlideCard key={slide.slug} slug={slide.slug}>
                  <SlideThumbnail
                    src={slide.previewUrl}
                    alt={t("slideAltFull", { number: i + 1, total: slidesWithPreview.length }) + (deckName ? `: ${deckName}` : "")}
                    index={i}
                    slug={slide.slug}
                    onClick={() => { openSlideInFullView(slide.slug); onSlideClick?.(i + 1) }}
                    updated={updatedIds.has(slide.slug)}
                    slideSize={isHtml ? slideSize : undefined}
                    className="slide-cv border border-border/40 hover:border-border-hover hover:-translate-y-[1px] hover:shadow-[0_4px_16px_oklch(0_0_0/30%)] transition-all duration-200 cursor-pointer group"
                  >
                    <span className="absolute bottom-1.5 right-2 text-[11px] font-medium text-white/30 group-hover:text-white/50 transition-colors">
                      {i + 1}
                    </span>
                    {chapters.get(slide.slug) && <ChapterBand chapter={chapters.get(slide.slug)!} />}
                  </SlideThumbnail>
                </SlideCard>
              ))}
            </AnimatePresence>
          </div>
        ) : (
          /* Full view: cap height so one slide always fits the viewport
             (100vh minus header + paddings). Width follows aspect ratio. */
          <div className="mx-auto w-full space-y-4"
               style={{ maxWidth: `calc((100vh - 170px) * ${deckAr})` }}>
          <AnimatePresence initial={false}>
          {slidesWithPreview.map((slide, i) => (
            <SlideCard key={slide.slug} slug={slide.slug} reviewSlide={reviewOn} className={reviewOn ? "relative group/slide" : undefined}>
            {slide.composeUrl && defsUrl ? (
              <AnimatedSlidePreview
                defsUrl={defsUrl}
                composeUrl={slide.composeUrl}
                blockUrls={slide.blockUrls}
                slug={slide.slug}
                skipAnimation={hadSlidesOnMount.current && !firstComposeSeen}
                knownUrl={hadSlidesOnMount.current ? (knownComposeUrls.get(slide.slug) || null) : null}
                onAspectRatio={handleAspectRatio}
                defsMounted={deckDefsReady}
                fallback={
                  <SlideThumbnail
                    src={slide.previewUrl}
                    alt={t("slideAlt", { number: i + 1 })}
                    index={i}
                    slug={slide.slug}
                    onClick={() => onSlideClick?.(i + 1)}
                    onAspectRatio={handleAspectRatio}
                    className="slide-cv slide-shadow w-full cursor-pointer hover:ring-2 hover:ring-primary/50 transition-shadow"
                  />
                }
              />
            ) : (
              <SlideThumbnail
                src={slide.previewUrl}
                alt={t("slideAltFull", { number: i + 1, total: slidesWithPreview.length }) + (deckName ? `: ${deckName}` : "")}
                index={i}
                slug={slide.slug}
                onClick={() => onSlideClick?.(i + 1)}
                updated={updatedIds.has(slide.slug)}
                onAspectRatio={handleAspectRatio}
                slideSize={isHtml ? slideSize : undefined}
                className="slide-cv slide-shadow w-full cursor-pointer hover:ring-2 hover:ring-primary/50 transition-shadow"
              />
            )}
            {reviewOn && <ReviewSlideLayer slug={slide.slug} index={i} />}
            {reviewOn && !toolOn && <ReviewSlideCta onClick={() => review?.setToolOn(true)} />}
            </SlideCard>
          ))}
          </AnimatePresence>
          </div>
        )}
      </div>
    )
  }

  // The root stands in for the deck surface's root until there is one: the surface's notices
  // are drawn inside it, at its bottom edge (NoticeProvider adds nothing until there is one).
  return (
    <div className="h-full flex flex-col">
      <NoticeProvider ref={noticeRef}>
      <OutlineProvider deckId={deckId ?? null} outline={specs?.outline ?? null} ports={ports ?? NO_PORTS} agentBusy={!!agentBusy} onDirtyChange={setOutlineDirty}>
      {defsUrl && viewMode === "full" && specTab === "slides" && (
        <DeckDefs defsUrl={defsUrl} onStatusChange={handleDefsStatus} />
      )}
      {/* Workspace bar: the deck, its phases, and the Slides tools — one row, wrapping when narrow */}
      <div className="@container flex-none flex flex-wrap items-center gap-x-4 gap-y-1 px-5 py-2 border-b border-border/40">
        <div className="flex min-w-0 items-center gap-2">
          <div className="min-w-0">
            <div className="flex items-center gap-2">
              <h2 className="text-[15px] font-semibold tracking-[-0.02em] truncate max-w-[240px]" title={deckName}>
                {deckName ? deckDisplay(deckName).title : t("preview")}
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
              {t("slideCount", { count: slidesWithPreview.length })}
              {ownerAlias && <span> · {t("byOwner", { owner: ownerAlias })}</span>}
            </p>
          </div>
          {headerActions}
        </div>
        <SpecStepNav
          specs={specs}
          activeTab={specTab}
          onTabChange={setSpecTab}
          slideCount={slidesWithPreview.length}
        />
        {specTab === "slides" && (
          <div className="ml-auto flex items-center gap-1">
            {reviewOn && <ReviewToolButton on={toolOn} onClick={() => review?.toggleTool()} />}
            {/* View mode toggle */}
            <div className="flex items-center rounded-lg border border-border/40 p-0.5 mr-1">
              <button
                onClick={() => setViewMode("full")}
                className={`p-1.5 rounded-md transition-colors ${viewMode === "full" ? "bg-background-hover text-foreground" : "text-muted-foreground hover:text-foreground"}`}
                aria-label={t("fullSizeView")}
              >
                <Rows3 className="h-3.5 w-3.5" />
              </button>
              <button
                onClick={() => { if (toolOn) review?.setToolOn(false); setViewMode("grid") }}
                className={`p-1.5 rounded-md transition-colors ${viewMode === "grid" ? "bg-background-hover text-foreground" : "text-muted-foreground hover:text-foreground"}`}
                aria-label={t("gridView")}
              >
                <LayoutGrid className="h-3.5 w-3.5" />
              </button>
            </div>
            {IS_LOCAL && deckId && (
              <button
                onClick={handleFolderOpen}
                className="inline-flex items-center gap-1.5 text-xs text-muted-foreground hover:text-foreground px-3 py-1.5 rounded-md hover:bg-accent transition-colors"
                aria-label={t("openFolder")}
                title={t("openFolder")}
              >
                <FolderOpen className="h-3.5 w-3.5" />
                <span className="@max-5xl:sr-only">{t("folder")}</span>
              </button>
            )}
            {isHtml && htmlUrl && (
              IS_LOCAL ? (
                <button onClick={handleHtmlOpen} className={HEADER_BUTTON} aria-label={t("openHtml")} title={t("openHtml")}>
                  <ExternalLink className="h-3.5 w-3.5" />
                  <span className="@max-5xl:sr-only">{t("open")}</span>
                </button>
              ) : (
                <>
                  {scriptWarnings && scriptWarnings.length > 0 && <ScriptWarningBadge warnings={scriptWarnings} />}
                  <button onClick={handleHtmlPresent} className={HEADER_BUTTON} aria-label={t("presentAria")} title={t("presentAria")}>
                    <Presentation className="h-3.5 w-3.5" />
                    <span className="@max-5xl:sr-only">{t("present")}</span>
                  </button>
                  <button onClick={() => void handleHtmlPdf()} className={HEADER_BUTTON} aria-label={t("pdfAria")} title={t("pdfAria")}>
                    <Printer className="h-3.5 w-3.5" />
                    <span className="@max-5xl:sr-only">{t("pdf")}</span>
                  </button>
                  <button onClick={() => void handleHtmlDownload()} className={HEADER_BUTTON} aria-label={t("downloadHtml")} title={t("downloadHtml")}>
                    <Download className="h-3.5 w-3.5" />
                    <span className="@max-5xl:sr-only">{t("formatHtml")}</span>
                  </button>
                </>
              )
            )}
            {pptxUrl && !isHtml && (
              IS_LOCAL ? (
                <button
                  onClick={handlePptxOpen}
                  className="inline-flex items-center gap-1.5 text-xs text-muted-foreground hover:text-foreground px-3 py-1.5 rounded-md hover:bg-accent transition-colors"
                  aria-label={t("openPptx")}
                  title={t("openPptx")}
                >
                  <FileText className="h-3.5 w-3.5" />
                  <span className="@max-5xl:sr-only">PPTX</span>
                </button>
              ) : (
                <DropdownMenu>
                  <DropdownMenuTrigger asChild>
                    <button className={HEADER_BUTTON} aria-label={t("downloadPptx")} title={t("downloadPptx")}>
                      <Download className="h-3.5 w-3.5" />
                      <span className="@max-5xl:sr-only">PPTX</span>
                    </button>
                  </DropdownMenuTrigger>
                  <DropdownMenuContent align="end">
                    <DropdownMenuItem
                      disabled={speakerNotes === "markdown"}
                      onSelect={() => void handlePptxDownload(true)}
                    >
                      {t("pptxWithNotes")}
                    </DropdownMenuItem>
                    <DropdownMenuItem onSelect={() => void handlePptxDownload(false)}>
                      {t("pptxWithoutNotes")}
                    </DropdownMenuItem>
                  </DropdownMenuContent>
                </DropdownMenu>
              )
            )}
          </div>
        )}
        {onOpenChat && (
          <button
            onClick={onOpenChat}
            className={`${HEADER_BUTTON} ${specTab === "slides" ? "" : "ml-auto"}`}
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

      {/* Content area */}
      {specTab === "slides" ? (
        renderSlidesContent()
      ) : (
        <SpecMarkdownPreview
          content={specs?.[specTab] ?? null}
          specName={specTab.charAt(0).toUpperCase() + specTab.slice(1)}
          specKey={specTab}
          onStyleSelect={specTab === "artDirection" ? onStyleSelect : undefined}
          onTemplateSelect={specTab === "artDirection" ? onTemplateSelect : undefined}
          currentTemplate={specTab === "artDirection" ? currentTemplate : undefined}
          idToken={idToken}
          deckId={deckId}
          outlineExists={specTab === "brief" ? (specs?.outline != null) : undefined}
        />
      )}
      </OutlineProvider>
      </NoticeProvider>
    </div>
  )
}
