// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * ReviewCommentCard — one fixed-position card for hovering a frame (peek) and for opening it
 * (edit). A frame without a comment peeks as a muted 「コメントなし」. Hover → click turns the
 * same card into the editor in place: its height morphs, the header buttons and footer fade in, the border takes
 * the annotation colour. Moving between frames while peeking glides the card over.
 *
 * Placement (`placeCard`): right of the frame, else left, else below, else above; beside the
 * frame its top is on the frame's tag. It stays inside the nearest `[data-slide-scroller]` from
 * top to bottom (the window where there is none) and inside the surface's root
 * (`[data-deck-surface]`; the window where there is none) from side to side. The
 * peek hides on scroll; the open card follows its frame. A pointerdown outside the card and the
 * comment layers saves and closes the editor (R3.3).
 *
 * The card is drawn where it is mounted, not in `document.body`: a view has no body of its own
 * to share. It is `position: fixed`; an ancestor that contains fixed boxes (a transform, a
 * container) moves the origin, so a zero-size anchor beside the card says where (0, 0) is.
 */

"use client"

import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react"
import { AutosizeTextarea } from "@/deck-surface/ui/AutosizeTextarea"
import { useTranslations } from "next-intl"
import { Trash2, X } from "lucide-react"
import { useCompositionSafe } from "@/deck-surface/ui/useCompositionSafe"
import { MentionText } from "./MentionText"
import { frameElement, useReview, type ReviewContextValue } from "./ReviewProvider"
import type { DraftFrame } from "./drafts"
import { placeCard } from "./placement"

const CARD_WIDTH = 300
const PEEK_DELAY_MS = 120
const LEAVE_MS = 110
const MORPH_MS = 230

type Mode = "peek" | "edit"
interface CardView { key: string; mode: Mode; phase: "enter" | "steady" | "leave"; glide: boolean; reveal: boolean; seq: number }

const ICON_BUTTON = "inline-flex h-7 w-7 items-center justify-center rounded-md text-foreground-muted transition-colors hover:bg-background-hover hover:text-foreground"

export function ReviewCommentCard() {
  const review = useReview()
  const t = useTranslations("deckSurface.comments")
  const cardRef = useRef<HTMLDivElement>(null)
  const originRef = useRef<HTMLSpanElement>(null)
  const reviewRef = useRef(review)
  useEffect(() => { reviewRef.current = review })

  /* ── What the card should show ── */
  const active = review?.enabled ? review : null
  const targetKey = active ? (active.editor?.key ?? active.peek) : null
  const found = active && targetKey ? active.lookup(targetKey) : null
  const desired: { key: string; mode: Mode } | null = !active || !targetKey || !found ? null
    : { key: targetKey, mode: active.editor ? "edit" : "peek" }
  const desiredSig = desired ? `${desired.key}|${desired.mode}` : ""

  // Derive the card's transition from the change of target (state adjusted during render).
  const [view, setView] = useState<CardView | null>(null)
  const [sig, setSig] = useState("")
  if (sig !== desiredSig) {
    setSig(desiredSig)
    if (!desired) {
      if (view && view.phase !== "leave") setView({ ...view, phase: "leave" })
    } else if (!view || view.phase === "leave") {
      setView({ ...desired, phase: "enter", glide: false, reveal: false, seq: (view?.seq ?? 0) + 1 })
    } else if (view.key !== desired.key) {
      // Peek → peek glides over; opening another frame's card starts afresh.
      const glide = view.mode === "peek" && desired.mode === "peek"
      setView({ ...desired, phase: glide ? "steady" : "enter", glide, reveal: false, seq: glide ? view.seq : view.seq + 1 })
    } else {
      // Same frame, peek → open: morph in place.
      setView({ ...desired, phase: "steady", glide: false, reveal: view.mode === "peek", seq: view.seq })
    }
  }

  useEffect(() => {
    if (view?.phase !== "leave") return
    const timer = setTimeout(() => setView((v) => (v?.phase === "leave" ? null : v)), LEAVE_MS)
    return () => clearTimeout(timer)
  }, [view])

  /* ── Placement ── */
  const morphing = useRef(false)
  const lastHeight = useRef(0)
  const viewKey = useRef<string | null>(null)
  const place = useCallback(() => {
    const card = cardRef.current
    const key = viewKey.current
    if (!card || !key) return
    const el = frameElement(key)
    if (!el) return
    const b = el.getBoundingClientRect()
    const area = el.closest("[data-slide-scroller]")?.getBoundingClientRect()
    const root = el.closest("[data-deck-surface]")?.getBoundingClientRect()
    const at = placeCard(b, { width: CARD_WIDTH, height: card.offsetHeight }, {
      left: root ? root.left : 0, right: root ? root.right : window.innerWidth,
      top: area ? area.top : 0, bottom: area ? area.bottom : window.innerHeight,
    })
    // Where this fixed box's (0, 0) is on screen: the window's corner unless an ancestor contains it.
    const origin = originRef.current?.getBoundingClientRect()
    card.style.left = `${at.left - (origin?.left ?? 0)}px`
    card.style.top = `${at.top - (origin?.top ?? 0)}px`
    card.dataset.side = at.side
    if (!morphing.current) lastHeight.current = card.getBoundingClientRect().height
  }, [])

  // Height morph between modes (FLIP on height), then place.
  useLayoutEffect(() => {
    viewKey.current = view && view.phase !== "leave" ? view.key : null
    const card = cardRef.current
    if (!card || !view || view.phase === "leave") { if (!view) lastHeight.current = 0; return }
    const h0 = lastHeight.current
    card.style.height = ""
    const h1 = card.getBoundingClientRect().height
    let timer: ReturnType<typeof setTimeout> | undefined
    if (view.phase !== "enter" && h0 && Math.abs(h1 - h0) >= 1) {
      morphing.current = true
      card.style.overflow = "hidden"
      card.style.height = `${h0}px`
      void card.offsetHeight
      card.style.height = `${h1}px`
      timer = setTimeout(() => {
        morphing.current = false
        card.style.height = ""
        card.style.overflow = ""
        lastHeight.current = card.getBoundingClientRect().height
      }, MORPH_MS)
    }
    place()
    return () => { if (timer) { clearTimeout(timer); morphing.current = false } }
  }, [view, place])

  // Follow the frame while it is dragged, on resize, and on scroll (the peek hides instead).
  const onFrameMoved = review?.onFrameMoved
  useEffect(() => {
    if (!onFrameMoved) return
    const off = onFrameMoved(place)
    const onResize = () => place()
    const onScroll = () => {
      const r = reviewRef.current
      if (!r) return
      if (r.editor) place()
      else if (r.peek) r.setPeek(null)
    }
    window.addEventListener("resize", onResize)
    document.addEventListener("scroll", onScroll, true)
    return () => { off(); window.removeEventListener("resize", onResize); document.removeEventListener("scroll", onScroll, true) }
  }, [onFrameMoved, place])

  /* ── Hover → peek ── */
  const peekTimer = useRef<ReturnType<typeof setTimeout> | null>(null)
  const hovered = useRef<string | null>(null)
  const noPeek = useRef<string | null>(null)
  const prevEditorKey = useRef<string | null>(null)
  const editorKey = active?.editor?.key ?? null
  useEffect(() => {
    // No instant re-peek under the cursor right after a card closes.
    if (prevEditorKey.current && prevEditorKey.current !== editorKey) noPeek.current = prevEditorKey.current
    prevEditorKey.current = editorKey
  }, [editorKey])

  useEffect(() => {
    const clearTimer = () => { if (peekTimer.current) clearTimeout(peekTimer.current); peekTimer.current = null }
    const onMove = (e: MouseEvent) => {
      const r = reviewRef.current
      if (!r?.enabled) return
      const target = e.target instanceof Element ? e.target : null
      const key = target?.closest("[data-review-frame]")?.getAttribute("data-review-frame") ?? null
      hovered.current = key
      if (noPeek.current && key !== noPeek.current) noPeek.current = null
      if (r.editor) return
      if (!key) { clearTimer(); if (r.peek) r.setPeek(null); return }
      if (key === r.peek || peekTimer.current || r.isDragging() || noPeek.current === key) return
      if (r.peek) { r.setPeek(key); return } // moving between frames switches at once
      peekTimer.current = setTimeout(() => {
        peekTimer.current = null
        const cur = reviewRef.current
        const k = hovered.current
        if (cur && k && !cur.editor && !cur.isDragging() && noPeek.current !== k) cur.setPeek(k)
      }, PEEK_DELAY_MS)
    }
    document.addEventListener("mousemove", onMove)
    return () => { clearTimer(); document.removeEventListener("mousemove", onMove) }
  }, [])

  /* ── Outside pointerdown saves (R3.3) ── */
  const pinned = !!active?.editor
  useEffect(() => {
    if (!pinned) return
    const onDown = (e: PointerEvent) => {
      const el = e.target instanceof Element ? e.target : null
      if (el?.closest("[data-review-card]") || el?.closest("[data-review-layer]")) return
      reviewRef.current?.closeEditor(true)
    }
    document.addEventListener("pointerdown", onDown, true)
    return () => document.removeEventListener("pointerdown", onDown, true)
  }, [pinned])

  if (!review || !view) return null
  const shown = review.lookup(view.key)
  if (!shown) return null

  const name = shown.frame.name
  const slideIndex = review.slugs.indexOf(shown.frame.slide)
  const reveal = view.reveal ? "review-reveal" : ""
  const draftNames = new Set(review.drafts.map(d => d.name))
  const exists = (n: string) => draftNames.has(n)
  const mode = view.mode

  return (
    <>
    <span ref={originRef} className="review-card-origin" aria-hidden />
    <div
      key={`card-${view.seq}`}
      ref={cardRef}
      data-review-card
      data-surface="card"
      className="review-card"
      data-mode={mode}
      data-phase={view.phase}
      data-glide={view.glide}
      role={mode === "peek" ? "tooltip" : "dialog"}
      aria-label={t("frameLabel", { name })}
      // Esc anywhere in the open card (its buttons too) closes the card only; the editor handles its own.
      onKeyDown={(e) => {
        if (e.key !== "Escape" || mode !== "edit" || e.defaultPrevented) return
        e.preventDefault()
        review.closeEditor(false)
      }}
    >
      <div className="flex h-9 items-center gap-2 pl-3 pr-1.5">
        <span className="inline-flex h-5 flex-none items-center rounded-[5px] bg-human px-[7px] text-xs font-bold text-human-ink">{name}</span>
        {slideIndex >= 0 && <span className="text-xs text-foreground-muted">{t("slide", { n: slideIndex + 1 })}</span>}
        <span className="flex-1" />
        {mode === "edit" && !review.editor?.isNew && (
          <button type="button" className={`${ICON_BUTTON} ${reveal}`} aria-label={t("deleteLabel")} title={t("deleteLabel")} onClick={() => review.deleteFrame(name)}>
            <Trash2 className="h-[15px] w-[15px]" />
          </button>
        )}
        {mode !== "peek" && (
          <button type="button" className={`${ICON_BUTTON} ${reveal}`} aria-label={t("closeLabel")} title={t("closeLabel")} onClick={() => review.closeEditor(false)}>
            <X className="h-[15px] w-[15px]" />
          </button>
        )}
      </div>
      {mode === "edit" && view.phase !== "leave" ? (
        <CardEditor key={view.key} review={review} frame={shown.frame} reveal={view.reveal} onResize={place} />
      ) : shown.frame.text ? (
        <div className={`whitespace-pre-wrap break-words px-3 pb-2.5 text-sm leading-relaxed ${mode === "peek" ? "line-clamp-6" : ""}`}>
          <MentionText text={shown.frame.text} exists={exists} />
        </div>
      ) : (
        <div className="px-3 pb-2.5 text-sm text-foreground-muted" data-review-no-comment>{t("noComment")}</div>
      )}
    </div>
    </>
  )
}

interface CardEditorProps {
  review: ReviewContextValue
  frame: DraftFrame
  reveal: boolean
  onResize: () => void
}

/** The draft's textarea with `@` completion of the other frames, with or without a comment (R3.4). */
function CardEditor({ review, frame, reveal, onResize }: CardEditorProps) {
  const t = useTranslations("deckSurface.comments")
  const [value, setValue] = useState(frame.text)
  const [caret, setCaret] = useState(frame.text.length)
  const [mi, setMi] = useState(0)
  const ref = useRef<HTMLTextAreaElement>(null)
  const pendingCaret = useRef<number | null>(null)
  const { onCompositionStart, onCompositionEnd, getIsComposing } = useCompositionSafe()
  const { setEditorText, closeEditor, select } = review

  useEffect(() => {
    setEditorText(frame.text)
    const ta = ref.current
    if (ta) { ta.focus(); ta.setSelectionRange(ta.value.length, ta.value.length) }
  // Mount only: the editor starts from the saved text once per opening.
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  useLayoutEffect(() => {
    const ta = ref.current
    if (ta && pendingCaret.current !== null) {
      ta.focus()
      ta.setSelectionRange(pendingCaret.current, pendingCaret.current)
      pendingCaret.current = null
    }
    onResize()
  }, [value, onResize])

  const query = value.slice(0, caret).match(/@([A-Za-z]*)$/)
  const candidates = query
    ? review.drafts.filter(d => d.name !== frame.name && d.name.startsWith(query[1].toUpperCase()))
    : []
  const active = Math.min(mi, Math.max(0, candidates.length - 1))

  const change = (next: string, pos: number) => {
    setValue(next)
    setCaret(pos)
    setEditorText(next)
  }
  const insertMention = (name: string) => {
    const before = value.slice(0, caret).replace(/@([A-Za-z]*)$/, `@${name} `)
    const next = before + value.slice(caret)
    pendingCaret.current = before.length
    change(next, before.length)
    setMi(0)
  }

  return (
    <>
      <AutosizeTextarea
        ref={ref}
        minRows={1}
        maxRows={8}
        value={value}
        name="comment"
        placeholder={t("placeholder")}
        aria-label={t("frameLabel", { name: frame.name })}
        className="block max-h-[200px] min-h-8 w-full resize-none overflow-auto border-0 bg-transparent px-3 pb-1 text-sm leading-relaxed outline-none placeholder:text-foreground-muted"
        onChange={(e) => { change(e.target.value, e.target.selectionStart); setMi(0) }}
        // While a mention insert is pending, the DOM still holds the old caret.
        onSelect={(e) => { if (pendingCaret.current === null) setCaret(e.currentTarget.selectionStart) }}
        onCompositionStart={onCompositionStart}
        onCompositionEnd={onCompositionEnd}
        onKeyDown={(e) => {
          if (getIsComposing(e)) return // IME: Enter confirms the conversion, it must not save
          if (candidates.length) {
            if (e.key === "ArrowDown") { e.preventDefault(); setMi((active + 1) % candidates.length); return }
            if (e.key === "ArrowUp") { e.preventDefault(); setMi((active - 1 + candidates.length) % candidates.length); return }
            if (e.key === "Enter" || e.key === "Tab") { e.preventDefault(); insertMention(candidates[active].name); return }
          }
          if (e.key === "Enter" && !e.shiftKey) {
            e.preventDefault()
            closeEditor(true)
            select(null)
            return
          }
          if (e.key === "Escape") {
            e.preventDefault()
            e.stopPropagation()
            closeEditor(false)
          }
        }}
      />
      {candidates.length > 0 && (
        <div role="listbox" aria-label={t("mentionList")} className="mx-2 mb-2 overflow-hidden rounded-lg border border-border-hover bg-background-raised">
          {candidates.map((d, i) => (
            <div
              key={d.name}
              role="option"
              aria-selected={i === active}
              className={`flex cursor-pointer items-center gap-2 px-2 py-1.5 text-sm ${i === active ? "bg-background-hover" : "hover:bg-background-hover"}`}
              onMouseDown={(e) => { e.preventDefault(); insertMention(d.name) }}
            >
              <span className="inline-flex h-5 flex-none items-center rounded-[5px] bg-human px-[7px] text-xs font-bold text-human-ink">{d.name}</span>
              {d.text
                ? <span className="max-w-[170px] truncate text-foreground-secondary">{d.text}</span>
                : <span className="max-w-[170px] truncate text-foreground-muted">{t("noComment")}</span>}
              <span className="ml-auto text-xs text-foreground-muted">{t("slide", { n: review.slugs.indexOf(d.slide) + 1 })}</span>
            </div>
          ))}
        </div>
      )}
      <div className={`px-3 pb-2.5 text-xs text-foreground-muted ${reveal ? "review-reveal review-reveal-late" : ""}`}>{t("footer")}</div>
    </>
  )
}
