// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * HtmlDeckFrame — an HTML deck (output.html, reveal.js) playing in a sandboxed frame, and the
 * surface's talk with it: which slide to show, where the deck is, and the notes of its slide.
 *
 * The deck runs its own scripts, so it is in a `ui/SandboxFrame.tsx` with
 * `allow-scripts allow-popups allow-popups-to-escape-sandbox` only: the last token lets a link
 * opened from the deck (the engine gives external links `target="_blank"
 * rel="noopener noreferrer"`) load the site normally in its own tab, the deck itself staying
 * sandboxed. The frame never gets `allow-same-origin` (the deck would share the page's origin
 * and storage), `allow-top-navigation*` or `allow-modals`.
 *
 * What goes to the deck is a reveal.js call (`revealCall`) and nothing of the app's; what
 * comes back is read only from this frame (`SandboxFrame`) and only as reveal.js's message
 * (`parseRevealData`). After each load the frame asks the deck, until it answers, to report
 * where it is and to leave `S` to the page (reveal.js's own speaker view cannot reach a
 * sandboxed deck).
 *
 * A narrated deck's player (deck.json `"narration": true`) is also told it runs here
 * (`hostHello`): it then sends `S` pressed inside the deck up (`onSpeaker`), and with
 * `ownFullscreen` hides its bar's full screen button.
 *
 * The frame fills its parent; whoever places it sets the size and the aspect ratio.
 */

"use client"

import { useEffect, useImperativeHandle, useRef, useState } from "react"
import type { Ref } from "react"
import { useTranslations } from "next-intl"
import type { RevealState } from "@/deck-surface/ports"
import { SandboxFrame, type SandboxFrameHandle } from "@/deck-surface/ui/SandboxFrame"
import { hostHello, notesText, parseDeckRequest, parseRevealData, revealCall } from "./revealMessages"

/** The sandbox of the player. */
export const HTML_PLAYER_SANDBOX = "allow-scripts allow-popups allow-popups-to-escape-sandbox"

/** How often, and how many times, a loaded deck is asked to report until it answers. */
const ASK_MS = 250
const ASK_TIMES = 40

export interface HtmlDeckFrameHandle {
  /** A call into the deck through reveal.js's postMessage API. */
  call(method: string, ...args: unknown[]): void
  focus(): void
  requestFullscreen(): void
}

export interface HtmlDeckFrameProps {
  /** The deck's URL. */
  src: string
  /** Which build `src` is: a new `src` of the same build (a re-signed URL) does not reload the deck. */
  build: string
  /** The deck's name, for the frame's title. */
  title?: string
  /** A slide to show, 0-based; each new `seq` moves there, even to the same index. */
  slide?: { index: number; seq: number }
  /** Called each time the frame loads. */
  onLoad?(): void
  /** Where the deck is, each time that changes. */
  onState?(state: RevealState): void
  /** The text of the notes of the deck's slide, each time the deck answers `getSlideNotes`. */
  onNotes?(text: string): void
  /** `S` pressed inside a narrated deck: open the speaker view. */
  onSpeaker?(): void
  /** The page has its own full screen button (Present): a narrated deck hides its bar's. */
  ownFullscreen?: boolean
  ref?: Ref<HtmlDeckFrameHandle>
}

function withoutFragment(url: string): string {
  return url.split("#")[0]
}

/**
 * The deck URL opened at a slide. reveal.js runs with `hash: true`, so `#/<index>` selects
 * the slide; a fragment does not change an S3 presigned URL's signature.
 */
export function deckUrlAtSlide(url: string, index: number | undefined): string {
  return index ? `${withoutFragment(url)}#/${index}` : withoutFragment(url)
}

function sameState(a: RevealState | null, b: RevealState): boolean {
  return !!a && a.indexh === b.indexh && a.indexv === b.indexv && a.indexf === b.indexf
}

export function HtmlDeckFrame({ src, build, title, slide, onLoad, onState, onNotes, onSpeaker, ownFullscreen = false, ref }: HtmlDeckFrameProps) {
  const t = useTranslations("deckSurface.slides")
  const frameRef = useRef<SandboxFrameHandle>(null)
  const loadedRef = useRef(false)
  const heardRef = useRef(false)
  const stateRef = useRef<RevealState | null>(null)
  const [loads, setLoads] = useState(0)

  useImperativeHandle(ref, () => ({
    call: (method, ...args) => frameRef.current?.post(revealCall(method, ...args)),
    focus: () => frameRef.current?.focus(),
    requestFullscreen: () => frameRef.current?.requestFullscreen(),
  }), [])

  // A re-signed URL of the same build must not reload the deck (and lose its slide); a new
  // build does reload it.
  const [frameSrc, setFrameSrc] = useState(() => deckUrlAtSlide(src, slide?.index))
  const builtRef = useRef(build)
  useEffect(() => {
    if (builtRef.current === build) return
    builtRef.current = build
    loadedRef.current = false
    setFrameSrc(src)
  }, [build, src])

  // The first src already opens the requested slide; later requests go to the loaded deck,
  // or into the URL of one still loading.
  const initialSeq = useRef(slide?.seq)
  const index = slide?.index
  const seq = slide?.seq
  useEffect(() => {
    if (index === undefined || seq === initialSeq.current) return
    initialSeq.current = seq
    if (loadedRef.current) frameRef.current?.post(revealCall("slide", index))
    else setFrameSrc((current) => deckUrlAtSlide(current, index))
  }, [index, seq])

  // After each load (a reload starts the deck over): until the deck answers, ask it to report
  // where it is and to turn off its own `S`. It may still be starting when its frame loads.
  useEffect(() => {
    if (!loads) return
    heardRef.current = false
    let asked = 0
    let timer: ReturnType<typeof setTimeout>
    const ask = () => {
      if (heardRef.current || asked++ >= ASK_TIMES) return
      frameRef.current?.post(revealCall("configure", { postMessageEvents: true, keyboard: { 83: null } }))
      frameRef.current?.post(revealCall("getSlideNotes"))
      frameRef.current?.post(hostHello(ownFullscreen))
      timer = setTimeout(ask, ASK_MS)
    }
    ask()
    return () => clearTimeout(timer)
  }, [loads, ownFullscreen])

  const hear = (data: unknown) => {
    if (parseDeckRequest(data) === "speaker-view") {
      onSpeaker?.()
      return
    }
    const message = parseRevealData(data)
    if (!message) return
    heardRef.current = true
    const state = message.state
    if (state && !sameState(stateRef.current, state)) {
      stateRef.current = state
      onState?.(state)
    }
    if (message.eventName === "callback" && message.method === "getSlideNotes") onNotes?.(notesText(message.result))
  }

  return (
    <SandboxFrame
      ref={frameRef}
      src={frameSrc}
      title={title ? t("playerTitleNamed", { name: title }) : t("playerTitle")}
      sandbox={HTML_PLAYER_SANDBOX}
      allow="fullscreen *"
      referrerPolicy="no-referrer"
      onLoad={() => {
        loadedRef.current = true
        setLoads((n) => n + 1)
        onLoad?.()
      }}
      onMessage={hear}
      className="h-full w-full border-0"
    />
  )
}
