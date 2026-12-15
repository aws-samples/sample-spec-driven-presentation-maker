// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * HtmlSpeakerView — the speaker view of an HTML deck, drawn by the Web UI in a window of its own.
 *
 * reveal.js's own speaker view cannot run from the sandboxed player (the deck has an opaque
 * origin, and the notes plugin's popup needs to reach the deck's own origin). So the page that
 * frames the deck draws it: the deck in the player reports where it is (reveal.js
 * `postMessageEvents`), and this view shows that slide and the next one in two more frames of
 * the same deck, in the engine's receiver mode (`#sdpm-receiver`: no URL hash, no `S`), with
 * the notes as text and a timer. Its keys and buttons move the deck in the player.
 *
 * It is rendered into the window `useSpeakerWindow` opens (a portal), so it is styled inline:
 * that window has none of the app's stylesheets.
 */

"use client"

import { useEffect, useRef, useState, type CSSProperties } from "react"
import { useTranslations } from "next-intl"
import { parseRevealMessage, revealCall, type RevealState } from "@/lib/revealMessages"
import { previewIdentity } from "@/lib/preview"

/** The speaker view's slide frames run the deck's scripts and nothing else. */
export const SPEAKER_FRAME_SANDBOX = "allow-scripts"

/**
 * Receiver-mode parameters (the engine's `_RECEIVER_KEYS`): a still copy of the deck that
 * reports its events. `scrollActivationWidth=false`: a frame narrower than 435 px would
 * otherwise turn into reveal.js's scroll view, where the slides no longer step.
 */
const RECEIVER = "#sdpm-receiver?controls=false&progress=false&history=false&transition=none&autoSlide=0&backgroundTransition=none&scrollActivationWidth=false&postMessageEvents=true"

const NEXT_KEYS = new Set(["ArrowRight", "ArrowDown", "PageDown", " ", "n", "N"])
const PREV_KEYS = new Set(["ArrowLeft", "ArrowUp", "PageUp", "p", "P"])

/** `m:ss`, or `h:mm:ss` from an hour. */
export function elapsed(ms: number): string {
  const total = Math.max(0, Math.floor(ms / 1000))
  const h = Math.floor(total / 3600)
  const m = Math.floor((total % 3600) / 60)
  const s = String(total % 60).padStart(2, "0")
  return h > 0 ? `${h}:${String(m).padStart(2, "0")}:${s}` : `${m}:${s}`
}

interface HtmlSpeakerViewProps {
  /** The window the view is drawn in (its keys are read there). */
  win: Window
  /** Absolute deck URL without a fragment. */
  deckUrl: string
  slideSize: { width: number; height: number }
  /** Where the deck in the player is; null until it has said so. */
  state: RevealState | null
  notes: string
  onNext: () => void
  onPrev: () => void
}

function SlideFrame({ win, src, title, state, upcoming, ratio }: {
  win: Window; src: string; title: string; state: RevealState | null; upcoming: boolean; ratio: string
}) {
  const ref = useRef<HTMLIFrameElement>(null)
  // reveal.js takes calls only once it has started, which it says with "ready" (receiver
  // mode posts its events too); only that frame's messages count.
  const [ready, setReady] = useState(0)
  useEffect(() => {
    const onMessage = (event: MessageEvent) => {
      if (parseRevealMessage(event, ref.current?.contentWindow)?.eventName === "ready") setReady((n) => n + 1)
    }
    win.addEventListener("message", onMessage)
    return () => win.removeEventListener("message", onMessage)
  }, [win])
  useEffect(() => {
    const target = ref.current?.contentWindow
    if (!target || !state || !ready) return
    target.postMessage(revealCall("setState", state), "*") // nosemgrep: wildcard-postmessage-configuration — opaque-origin sandboxed frame, payload is a slide position
    if (upcoming) target.postMessage(revealCall("next"), "*") // nosemgrep: wildcard-postmessage-configuration — opaque-origin sandboxed frame, no data
  }, [state, upcoming, ready])
  return (
    <iframe
      ref={ref}
      src={src}
      title={title}
      sandbox={SPEAKER_FRAME_SANDBOX}
      referrerPolicy="no-referrer"
      tabIndex={-1}
      style={{ display: "block", width: "100%", aspectRatio: ratio, border: 0, background: "#000", pointerEvents: "none" }}
    />
  )
}

export function HtmlSpeakerView({ win, deckUrl, slideSize, state, notes, onNext, onPrev }: HtmlSpeakerViewProps) {
  const t = useTranslations("carousel")
  const [startedAt, setStartedAt] = useState(() => Date.now())
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    const id = setInterval(() => setNow(Date.now()), 1000)
    return () => clearInterval(id)
  }, [])

  const next = useRef(onNext)
  const prev = useRef(onPrev)
  useEffect(() => {
    next.current = onNext
    prev.current = onPrev
  })
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.altKey || e.ctrlKey || e.metaKey) return
      if ((e.target as Element | null)?.closest?.("button")) return
      if (NEXT_KEYS.has(e.key)) { e.preventDefault(); next.current() }
      else if (PREV_KEYS.has(e.key)) { e.preventDefault(); prev.current() }
    }
    win.document.addEventListener("keydown", onKey)
    return () => win.document.removeEventListener("keydown", onKey)
  }, [win])

  const ratio = `${slideSize.width}/${slideSize.height}`
  // The URL the view opened with stays while it is the same build: a re-signed URL must not
  // reload the slide frames.
  const identity = previewIdentity(deckUrl)
  const [frames, setFrames] = useState(() => ({ identity, src: `${deckUrl}${RECEIVER}` }))
  if (frames.identity !== identity) setFrames({ identity, src: `${deckUrl}${RECEIVER}` })
  const src = frames.src
  const button: CSSProperties = {
    font: "inherit", fontSize: 13, padding: "4px 12px", borderRadius: 6,
    border: "1px solid #555", background: "#2a2a2a", color: "#eee", cursor: "pointer",
  }
  return (
    <div style={{ display: "flex", flexDirection: "column", height: "100vh", boxSizing: "border-box", padding: 16, gap: 12,
      background: "#161616", color: "#eee", font: "14px/1.5 system-ui, -apple-system, 'Segoe UI', sans-serif" }}>
      <div style={{ display: "flex", alignItems: "center", gap: 12 }}>
        <span data-testid="speaker-timer" aria-label={t("speakerTimer")} style={{ fontSize: 28, fontVariantNumeric: "tabular-nums" }}>
          {elapsed(now - startedAt)}
        </span>
        <button type="button" style={button} onClick={() => { setStartedAt(Date.now()); setNow(Date.now()) }}>{t("speakerResetTimer")}</button>
        <span style={{ flex: 1 }} />
        <span data-testid="speaker-slide" style={{ color: "#aaa" }}>
          {state ? t("speakerSlide", { number: state.indexh + 1 }) : t("speakerWaiting")}
        </span>
        <button type="button" style={button} onClick={onPrev}>{t("speakerPrev")}</button>
        <button type="button" style={button} onClick={onNext}>{t("speakerNext")}</button>
      </div>
      <div style={{ display: "grid", gridTemplateColumns: "3fr 2fr", gap: 16, alignItems: "start" }}>
        <section aria-label={t("speakerCurrent")}>
          <div style={{ fontSize: 12, color: "#aaa", marginBottom: 4 }}>{t("speakerCurrent")}</div>
          <SlideFrame win={win} src={src} title={t("speakerCurrent")} state={state} upcoming={false} ratio={ratio} />
        </section>
        <section aria-label={t("speakerUpcoming")}>
          <div style={{ fontSize: 12, color: "#aaa", marginBottom: 4 }}>{t("speakerUpcoming")}</div>
          <SlideFrame win={win} src={src} title={t("speakerUpcoming")} state={state} upcoming ratio={ratio} />
        </section>
      </div>
      <section aria-label={t("speakerNotes")} style={{ flex: 1, minHeight: 0, overflowY: "auto", borderTop: "1px solid #333", paddingTop: 8 }}>
        <div style={{ fontSize: 12, color: "#aaa", marginBottom: 4 }}>{t("speakerNotes")}</div>
        <div data-testid="speaker-notes" style={{ whiteSpace: "pre-wrap", fontSize: 18 }}>
          {notes || <span style={{ color: "#777" }}>{t("speakerNoNotes")}</span>}
        </div>
      </section>
    </div>
  )
}
