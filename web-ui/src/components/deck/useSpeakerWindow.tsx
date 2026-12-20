// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * useSpeakerWindow — the Web UI's speaker view of an HTML deck, in a window of its own: the
 * `speaker` port of the deck surface (`SpeakerPort`).
 *
 * reveal.js's own speaker view cannot reach a sandboxed deck, so the Web UI draws one
 * (`HtmlSpeakerView`) into a window it opens, through a portal the page renders. The window
 * is one per browser (`SPEAKER_WINDOW`), reused when it is opened again. Nothing tells the
 * page when the reader closes it, so the hook looks; it closes with the page.
 *
 * The view's slide frames load the latest deck URL when the window opens (the player's own
 * URL may have been signed long ago, and a signature lasts 15 minutes), and keep it while it
 * is the same build, so a re-signed URL does not reload them.
 *
 * `useSpeakerControls` wires a player (`HtmlDeckFrame`) to the port, for the players outside
 * the surface: the button, the `S` key, the notes of the deck's slide.
 */

"use client"

import { useCallback, useEffect, useMemo, useState, type ReactNode, type RefObject } from "react"
import { createPortal } from "react-dom"
import { useTranslations } from "next-intl"
import type { HtmlDeckFrameHandle, RevealState, SpeakerLive, SpeakerPort } from "@/deck-surface"
import { previewIdentity } from "@/lib/preview"
import { HtmlSpeakerView } from "@/components/deck/HtmlSpeakerView"

/** The window name of the speaker view: one per browser, reused when it is opened again. */
export const SPEAKER_WINDOW = "sdpm-speaker-view"
const FEATURES = "popup,width=1100,height=720"

function withoutFragment(url: string): string {
  return url.split("#")[0]
}

interface SpeakerWindowOptions {
  /** The deck's URL as it is now. */
  htmlUrl: string
  deckName?: string
  /** Canvas size in CSS px; sets the view's slide frames' aspect ratio. */
  slideSize?: { width: number; height: number }
}

export function useSpeakerWindow({ htmlUrl, deckName, slideSize }: SpeakerWindowOptions): { port: SpeakerPort; portal: ReactNode } {
  const t = useTranslations("presenting")
  const [win, setWin] = useState<Window | null>(null)
  const [live, setLive] = useState<SpeakerLive | null>(null)
  const [speakerUrl, setSpeakerUrl] = useState<string | null>(null)

  const port = useMemo<SpeakerPort>(() => ({
    open(next) {
      if (win && !win.closed) {
        win.focus()
        setLive(next)
        return
      }
      let opened = window.open("", SPEAKER_WINDOW, FEATURES)
      if (opened) {
        // A window of that name left over from an earlier page holds a dead copy of the view;
        // if it has gone on to another site its document cannot be reached, so use a new one.
        try {
          opened.document.body.replaceChildren()
        } catch {
          opened.close()
          opened = window.open("", `${SPEAKER_WINDOW}-${Date.now()}`, FEATURES)
        }
      }
      if (!opened) throw new Error("The browser did not open the speaker view's window")
      opened.document.title = deckName ? t("speakerTitleNamed", { name: deckName }) : t("speakerTitle")
      opened.document.documentElement.style.colorScheme = "dark"
      opened.document.body.style.margin = "0"
      setSpeakerUrl(withoutFragment(htmlUrl))
      setLive(next)
      setWin(opened)
    },
    update(next) {
      if (win && !win.closed) setLive(next)
    },
    close() {
      if (win && !win.closed) win.close()
      setWin(null)
    },
  }), [win, htmlUrl, deckName, t])

  // A new build while the view is open: its frames load the new deck.
  if (speakerUrl !== null && previewIdentity(speakerUrl) !== previewIdentity(withoutFragment(htmlUrl))) {
    setSpeakerUrl(withoutFragment(htmlUrl))
  }

  // The reader closes the window: nothing tells this page, so look.
  useEffect(() => {
    if (!win) return
    const watch = setInterval(() => { if (win.closed) setWin(null) }, 500)
    return () => clearInterval(watch)
  }, [win])

  // The view goes with the page.
  useEffect(() => () => { if (win && !win.closed) win.close() }, [win])

  const width = slideSize?.width ?? 1920
  const height = slideSize?.height ?? 1080
  const deckUrl = speakerUrl && typeof window !== "undefined" ? new URL(speakerUrl, window.location.href).href : speakerUrl ?? ""
  const portal = win && !win.closed && live
    ? createPortal(
      <HtmlSpeakerView
        win={win}
        deckUrl={deckUrl}
        slideSize={{ width, height }}
        state={live.state}
        notes={live.notes}
        onNext={live.next}
        onPrev={live.prev}
      />,
      win.document.body,
    )
    : null
  return { port, portal }
}

/** Whether a key press belongs to a field (the chat box, a search) rather than the page. */
function typing(target: EventTarget | null): boolean {
  const el = target as HTMLElement | null
  return !!el && (el.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(el.tagName ?? ""))
}

/**
 * A player and the speaker view's port, wired together: the deck's position and notes go to
 * the view, its next and previous to the deck, and `open` (the button, and `S` outside a text
 * field) opens it; `onRefused` when the browser does not let the window open.
 */
export function useSpeakerControls(frame: RefObject<HtmlDeckFrameHandle | null>, port: SpeakerPort, onRefused: () => void) {
  const [state, setState] = useState<RevealState | null>(null)
  const [notes, setNotes] = useState("")
  const live = useMemo<SpeakerLive>(() => ({
    state,
    notes,
    next: () => frame.current?.call("next"),
    prev: () => frame.current?.call("prev"),
  }), [frame, state, notes])
  useEffect(() => { port.update(live) }, [port, live])

  const onState = useCallback((next: RevealState) => {
    setState(next)
    frame.current?.call("getSlideNotes")
  }, [frame])

  const open = useCallback(() => {
    try {
      port.open(live)
    } catch {
      onRefused()
    }
  }, [port, live, onRefused])

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.key !== "s" && e.key !== "S") || e.altKey || e.ctrlKey || e.metaKey || e.repeat || e.defaultPrevented) return
      if (typing(e.target)) return
      e.preventDefault()
      open()
    }
    window.addEventListener("keydown", onKey)
    return () => window.removeEventListener("keydown", onKey)
  }, [open])

  return { onState, onNotes: setNotes, open }
}
