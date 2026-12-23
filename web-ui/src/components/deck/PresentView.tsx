// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * PresentView — the Present page of an HTML deck (`/present/#<deckId>`).
 *
 * Present is for the signed-in reader: the page sits behind the Web UI's sign-in like every
 * other page, and gives no link of its own. It plays the deck in the deck surface's player
 * (`HtmlDeckFrame`, the in-app sandbox) filling the window, above a bar of its own (the deck's
 * name, the Web UI's speaker view, full screen), and the deck takes the keys as soon as it
 * loads. The deck's URL is the in-app one (`GET /decks/{id}` `htmlUrl`, 15 minutes), fetched by the
 * page and fetched again before it runs out, so a reload or a speaker view opened later in a
 * talk still loads; the deck already playing does not reload for a re-signed URL.
 */

"use client"

import { useCallback, useEffect, useRef, useState } from "react"
import { useTranslations } from "next-intl"
import { Maximize, NotebookText } from "lucide-react"
import { HtmlDeckFrame, type HtmlDeckFrameHandle } from "@/deck-surface"
import { getDeck } from "@/services/deckService"
import { previewIdentity } from "@/lib/preview"
import { notifyError } from "@/lib/errors"
import { presentDeckId } from "@/lib/present"
import { useSpeakerControls, useSpeakerWindow } from "@/components/deck/useSpeakerWindow"

/** How often the page asks for a fresh deck URL: well inside the URL's 15 minutes. */
export const PRESENT_REFRESH_MS = 10 * 60 * 1000

interface Deck {
  name: string
  htmlUrl: string
  slideSize?: { width: number; height: number }
}

export function PresentView({ idToken }: { idToken: string | undefined }) {
  const t = useTranslations("presenting")
  // The fragment is read after mount, so the first render matches the prerendered page.
  const [deckId, setDeckId] = useState<string | null | undefined>(undefined)
  useEffect(() => {
    const read = () => setDeckId(presentDeckId(window.location.hash))
    read()
    window.addEventListener("hashchange", read)
    return () => window.removeEventListener("hashchange", read)
  }, [])

  const [deck, setDeck] = useState<Deck | null>(null)
  const [error, setError] = useState<string | null>(null)
  useEffect(() => {
    if (!deckId || !idToken) return
    let stop = false
    const load = () => {
      getDeck(deckId, idToken)
        .then((d) => {
          if (stop) return
          if (d.outputFormat !== "html" || !d.htmlUrl) {
            setError(t("presentNotHtml"))
            return
          }
          setError(null)
          setDeck({ name: d.name, htmlUrl: d.htmlUrl, slideSize: d.slideSize })
        })
        .catch((err) => {
          console.error("Present: could not load the deck", err)
          if (!stop) setError(t("presentLoadFailed"))
        })
    }
    load()
    const refresh = setInterval(load, PRESENT_REFRESH_MS)
    return () => { stop = true; clearInterval(refresh) }
  }, [deckId, idToken, t])

  useEffect(() => {
    if (deck?.name) document.title = deck.name
  }, [deck?.name])

  if (deckId === null) return <Message text={t("presentNoDeck")} />
  if (error && !deck) return <Message text={error} />
  if (!deck) return <Message text={t("presentLoading")} />
  return <Player deck={deck} />
}

const BAR_BUTTON = "inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 text-xs text-neutral-300 transition-colors hover:bg-white/10 hover:text-white"

function Player({ deck }: { deck: Deck }) {
  const t = useTranslations("presenting")
  const ts = useTranslations("deckSurface.slides")
  const frame = useRef<HtmlDeckFrameHandle>(null)
  const { port, portal } = useSpeakerWindow({ htmlUrl: deck.htmlUrl, deckName: deck.name, slideSize: deck.slideSize })
  const refused = useCallback(() => notifyError(ts("errorSpeakerView")), [ts])
  const speaker = useSpeakerControls(frame, port, refused)
  return (
    <div className="flex h-screen w-screen flex-col bg-black">
      <div className="relative min-h-0 w-full flex-1 overflow-hidden bg-black">
        <HtmlDeckFrame
          ref={frame}
          src={deck.htmlUrl}
          build={previewIdentity(deck.htmlUrl.split("#")[0])}
          title={deck.name}
          // The deck takes the keys at once, with no click first.
          onLoad={() => frame.current?.focus()}
          onState={speaker.onState}
          onNotes={speaker.onNotes}
          onSpeaker={speaker.open}
          ownFullscreen
        />
      </div>
      <div className="flex w-full shrink-0 items-center justify-end gap-1 bg-black px-3 py-1">
        {deck.name && <span className="mr-auto truncate text-xs text-neutral-400">{deck.name}</span>}
        <button type="button" onClick={speaker.open} className={BAR_BUTTON} aria-keyshortcuts="S" title={ts("speakerViewHint")}>
          <NotebookText className="h-3.5 w-3.5" />
          {ts("speakerView")}
        </button>
        <button type="button" onClick={() => frame.current?.requestFullscreen()} className={BAR_BUTTON}>
          <Maximize className="h-3.5 w-3.5" />
          {t("presentFullScreen")}
        </button>
      </div>
      {portal}
    </div>
  )
}

function Message({ text }: { text: string }) {
  return (
    <div role="status" className="flex h-screen w-screen items-center justify-center bg-black text-sm text-neutral-300">
      {text}
    </div>
  )
}
