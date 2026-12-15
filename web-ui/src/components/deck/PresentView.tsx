// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * PresentView — the Present page of an HTML deck (`/decks/present/#<deckId>`).
 *
 * Present is for the signed-in reader: the page sits behind the Web UI's sign-in like every
 * other page, and gives no link of its own. It plays the deck the way the in-app player does
 * (`HtmlDeckPlayer`, same sandbox), filling the window, with the Web UI's speaker view. The
 * deck's URL is the in-app one (`GET /decks/{id}` `htmlUrl`, 15 minutes), fetched by the
 * page and fetched again before it runs out, so a reload or a speaker view opened later in a
 * talk still loads; the deck already playing does not reload for a re-signed URL.
 */

"use client"

import { useEffect, useState } from "react"
import { useTranslations } from "next-intl"
import { getDeck } from "@/services/deckService"
import { HtmlDeckPlayer } from "@/components/deck/HtmlDeckPlayer"
import { presentDeckId } from "@/lib/present"

/** How often the page asks for a fresh deck URL: well inside the URL's 15 minutes. */
export const PRESENT_REFRESH_MS = 10 * 60 * 1000

interface Deck {
  name: string
  htmlUrl: string
  slideSize?: { width: number; height: number }
}

export function PresentView({ idToken }: { idToken: string | undefined }) {
  const t = useTranslations("carousel")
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
  return <HtmlDeckPlayer layout="fill" htmlUrl={deck.htmlUrl} slideSize={deck.slideSize} deckName={deck.name} />
}

function Message({ text }: { text: string }) {
  return (
    <div role="status" className="flex h-screen w-screen items-center justify-center bg-black text-sm text-neutral-300">
      {text}
    </div>
  )
}
