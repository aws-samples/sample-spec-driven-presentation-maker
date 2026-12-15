// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * HtmlDeckPlayer — In-app view of an HTML deck (output.html, reveal.js).
 *
 * The deck runs its own scripts, so it is isolated in a sandboxed iframe:
 * `allow-scripts allow-popups allow-popups-to-escape-sandbox` only. The last
 * token lets a link opened from the deck (the engine gives external links
 * `target="_blank" rel="noopener noreferrer"`) load the site normally in its
 * own tab; the deck itself stays sandboxed. Never add `allow-same-origin` (the
 * deck would share the app's origin and storage), `allow-top-navigation*` or
 * `allow-modals`. Cloud URLs are S3 presigned URLs on a
 * different origin from the app; local URLs are served with a CSP `sandbox`
 * header as well.
 *
 * The speaker view (button, or `S` while the page has the keys) opens in a window of the
 * Web UI's own (`HtmlSpeakerView`): reveal.js's own speaker view cannot reach a sandboxed
 * deck, so the deck's own `S` is turned off. The deck reports where it is (reveal.js
 * `postMessageEvents`), and only messages from this player's frame are read.
 *
 * `layout="fill"` is the Present page: the deck fills the window above a bar with the
 * speaker view and full screen, and takes the keys as soon as it loads.
 */

"use client"

import { useCallback, useEffect, useRef, useState, type ReactNode } from "react"
import { createPortal } from "react-dom"
import { useTranslations } from "next-intl"
import { Maximize, NotebookText } from "lucide-react"
import { previewIdentity } from "@/lib/preview"
import { notifyError } from "@/lib/errors"
import { notesText, parseRevealMessage, revealCall, type RevealState } from "@/lib/revealMessages"
import { HtmlSpeakerView } from "@/components/deck/HtmlSpeakerView"

/** The iframe sandbox tokens of the in-app player (exported for tests). */
export const HTML_PLAYER_SANDBOX = "allow-scripts allow-popups allow-popups-to-escape-sandbox"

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
  /** "inline" (default): the deck page's player. "fill": the Present page, the whole window. */
  layout?: "inline" | "fill"
}

function withoutFragment(url: string): string {
  return url.split("#")[0]
}

/**
 * The deck URL opened at a slide. reveal.js runs with `hash: true`, so `#/<index>`
 * selects the slide; a fragment does not change an S3 presigned URL's signature.
 */
export function deckUrlAtSlide(url: string, index: number | undefined): string {
  return index ? `${withoutFragment(url)}#/${index}` : withoutFragment(url)
}

/** The window name of the speaker view: one per browser, reused when it is opened again. */
export const SPEAKER_WINDOW = "sdpm-speaker-view"

/** Whether a key press belongs to a field (the chat box, a search) rather than the page. */
function typing(target: EventTarget | null): boolean {
  const el = target as HTMLElement | null
  return !!el && (el.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(el.tagName ?? ""))
}

function sameState(a: RevealState | null, b: RevealState): boolean {
  return !!a && a.indexh === b.indexh && a.indexv === b.indexv && a.indexf === b.indexf
}

export function HtmlDeckPlayer({ htmlUrl, slideSize, deckName, slide, overlay, hovered, layout = "inline" }: HtmlDeckPlayerProps) {
  const fill = layout === "fill"
  const t = useTranslations("carousel")
  const width = slideSize?.width ?? 1920
  const height = slideSize?.height ?? 1080
  const frameRef = useRef<HTMLIFrameElement>(null)
  const loadedRef = useRef(false)
  const [loads, setLoads] = useState(0)

  // A re-signed URL for the same build must not reload the deck (and lose the
  // current slide); a new build does reload it.
  const [src, setSrc] = useState(() => deckUrlAtSlide(htmlUrl, slide?.index))
  useEffect(() => {
    setSrc((current) => {
      if (previewIdentity(withoutFragment(current)) === previewIdentity(htmlUrl)) return current
      loadedRef.current = false
      return htmlUrl
    })
  }, [htmlUrl])

  // The initial src already opens the requested slide; later requests go to the
  // loaded deck through reveal.js's postMessage API. The sandboxed deck has an
  // opaque origin, so the target origin cannot be narrower than "*"; the message
  // carries only a slide index.
  const initialSeq = useRef(slide?.seq)
  const index = slide?.index
  const seq = slide?.seq
  useEffect(() => {
    if (index === undefined || seq === initialSeq.current) return
    initialSeq.current = seq
    const target = frameRef.current?.contentWindow
    if (loadedRef.current && target) {
      target.postMessage(JSON.stringify({ method: "slide", args: [index] }), "*") // nosemgrep: wildcard-postmessage-configuration — opaque-origin sandboxed iframe, payload is a slide index
    } else {
      setSrc((current) => deckUrlAtSlide(current, index))
    }
  }, [index, seq])

  // --- Speaker view ---
  const [speaker, setSpeaker] = useState<Window | null>(null)
  // The deck URL the view's slide frames load: the latest `htmlUrl` when the view opens (the
  // player's own `src` may have been signed long ago, and a signature lasts 15 minutes), kept
  // while it is the same build so a re-signed URL does not reload the frames.
  const [speakerUrl, setSpeakerUrl] = useState<string | null>(null)
  const [deckState, setDeckState] = useState<RevealState | null>(null)
  const [notes, setNotes] = useState("")
  const heardRef = useRef(false)

  const callDeck = useCallback((method: string, ...args: unknown[]) => {
    frameRef.current?.contentWindow?.postMessage(revealCall(method, ...args), "*") // nosemgrep: wildcard-postmessage-configuration — opaque-origin sandboxed iframe, payload is a reveal.js call with no data of the app
  }, [])

  const openSpeaker = useCallback(() => {
    if (speaker && !speaker.closed) {
      speaker.focus()
      return
    }
    const features = "popup,width=1100,height=720"
    let win = window.open("", SPEAKER_WINDOW, features)
    if (win) {
      // A window of that name left over from an earlier page holds a dead copy of the view;
      // if it has gone on to another site its document cannot be reached, so use a new one.
      try {
        win.document.body.replaceChildren()
      } catch {
        win.close()
        win = window.open("", `${SPEAKER_WINDOW}-${Date.now()}`, features)
      }
    }
    if (!win) {
      notifyError(t("errorSpeakerView"))
      return
    }
    win.document.title = deckName ? t("speakerTitleNamed", { name: deckName }) : t("speakerTitle")
    win.document.documentElement.style.colorScheme = "dark"
    win.document.body.style.margin = "0"
    setSpeakerUrl(withoutFragment(htmlUrl))
    setNotes("")
    setSpeaker(win)
    callDeck("getSlideNotes")
  }, [speaker, deckName, htmlUrl, t, callDeck])

  // A new build while the view is open: its frames load the new deck.
  if (speakerUrl !== null && previewIdentity(speakerUrl) !== previewIdentity(withoutFragment(htmlUrl))) {
    setSpeakerUrl(withoutFragment(htmlUrl))
  }

  // After each load (a reload starts the deck over): ask the deck to report where it is and
  // turn off its own `S` (reveal.js's speaker view, which cannot run here), until it answers.
  // It may still be starting when its frame loads.
  useEffect(() => {
    if (!loads) return
    heardRef.current = false
    let tries = 0
    let timer: ReturnType<typeof setTimeout>
    const ask = () => {
      if (heardRef.current || tries++ > 40) return
      callDeck("configure", { postMessageEvents: true, keyboard: { 83: null } })
      callDeck("getSlideNotes")
      timer = setTimeout(ask, 250)
    }
    ask()
    return () => clearTimeout(timer)
  }, [loads, callDeck])

  const speakerOpen = !!speaker
  useEffect(() => {
    const onMessage = (event: MessageEvent) => {
      const message = parseRevealMessage(event, frameRef.current?.contentWindow)
      if (!message) return
      heardRef.current = true
      const state = message.state
      if (state) setDeckState((current) => (sameState(current, state) ? current : state))
      if (message.eventName === "callback") {
        if (message.method === "getSlideNotes") setNotes(notesText(message.result))
      } else if (speakerOpen) {
        callDeck("getSlideNotes")
      }
    }
    window.addEventListener("message", onMessage)
    return () => window.removeEventListener("message", onMessage)
  }, [speakerOpen, callDeck])

  // The reader closes the window: nothing tells this page, so look.
  useEffect(() => {
    if (!speaker) return
    const watch = setInterval(() => { if (speaker.closed) setSpeaker(null) }, 500)
    return () => clearInterval(watch)
  }, [speaker])

  // The view goes with the player.
  useEffect(() => () => { if (speaker && !speaker.closed) speaker.close() }, [speaker])

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.key !== "s" && e.key !== "S") || e.altKey || e.ctrlKey || e.metaKey || e.repeat || e.defaultPrevented) return
      if (typing(e.target)) return
      e.preventDefault()
      openSpeaker()
    }
    window.addEventListener("keydown", onKey)
    return () => window.removeEventListener("keydown", onKey)
  }, [openSpeaker])

  const deckUrl = speakerUrl && typeof window !== "undefined" ? new URL(speakerUrl, window.location.href).href : speakerUrl ?? ""
  const barStyle = fill ? undefined : { maxWidth: `calc((100vh - 170px) * ${width / height})` }
  const barButton = fill
    ? "inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 text-xs text-neutral-300 transition-colors hover:bg-white/10 hover:text-white"
    : "inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 text-xs text-muted-foreground transition-colors hover:bg-accent hover:text-foreground"

  const player = (
    <>
    <div
      className={fill
        ? "relative min-h-0 w-full flex-1 overflow-hidden bg-black"
        : "group/slide slide-shadow relative mx-auto w-full overflow-hidden rounded-lg bg-black"}
      style={fill ? undefined : { aspectRatio: `${width}/${height}`, maxWidth: `calc((100vh - 170px) * ${width / height})` }}
      data-hover={hovered ? "" : undefined}
    >
      <iframe
        ref={frameRef}
        src={src}
        title={deckName ? t("playerTitleNamed", { name: deckName }) : t("playerTitle")}
        sandbox={HTML_PLAYER_SANDBOX}
        allow="fullscreen *"
        referrerPolicy="no-referrer"
        onLoad={() => {
          loadedRef.current = true
          setLoads((n) => n + 1)
          // Present: the deck takes the keys at once, with no click first.
          if (fill) frameRef.current?.focus()
        }}
        className="h-full w-full border-0"
      />
      {overlay}
    </div>
    <div className={fill ? "flex w-full shrink-0 items-center justify-end gap-1 bg-black px-3 py-1" : "mx-auto mt-2 flex w-full justify-end"} style={barStyle}>
      {fill && deckName && <span className="mr-auto truncate text-xs text-neutral-400">{deckName}</span>}
      <button
        type="button"
        onClick={openSpeaker}
        className={barButton}
        aria-keyshortcuts="S"
        title={t("speakerViewHint")}
      >
        <NotebookText className="h-3.5 w-3.5" />
        {t("speakerView")}
      </button>
      {fill && (
        <button type="button" onClick={() => { void frameRef.current?.requestFullscreen?.() }} className={barButton}>
          <Maximize className="h-3.5 w-3.5" />
          {t("presentFullScreen")}
        </button>
      )}
    </div>
    {speaker && !speaker.closed && createPortal(
      <HtmlSpeakerView
        win={speaker}
        deckUrl={deckUrl}
        slideSize={{ width, height }}
        state={deckState}
        notes={notes}
        onNext={() => callDeck("next")}
        onPrev={() => callDeck("prev")}
      />,
      speaker.document.body,
    )}
    </>
  )
  return fill ? <div className="flex h-screen w-screen flex-col bg-black">{player}</div> : player
}
