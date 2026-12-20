// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * useWorkspace — Manages workspace state: active deck, polling, hash routing.
 *
 * Extracted from decks/page.tsx to reduce God Component complexity.
 *
 * @param idToken - Cognito ID token for API calls
 * @param isAuthenticated - Whether the user is authenticated
 * @returns Workspace state and navigation callbacks
 */

"use client"

import { useEffect, useState, useRef, useCallback } from "react"
import { getDeck, DeckDetail } from "@/services/deckService"
import { isHtmlPreview, previewIdentity } from "@/lib/preview"
import { MOBILE_BREAKPOINT } from "@/hooks/UseMobile"

/**
 * HTML deck URLs are 15-minute S3 presigned URLs. A stabilised URL is swapped for
 * the fresh one after this age (same file, new signature) so a frame that mounts
 * later never gets an expired link; mounted frames ignore the swap (identity is
 * unchanged), so nothing reloads.
 */
const HTML_URL_REFRESH_MS = 10 * 60 * 1000

type StableUrl = { url: string; at: number }

/**
 * Keep `cached` while it points at the same file, so a re-signed URL does not
 * re-download anything; take `fresh` when the file changed (or, for HTML URLs,
 * when the cached signature is getting old).
 */
function stabilise(cache: Map<string, StableUrl>, key: string, fresh: string): string {
  const cached = cache.get(key)
  const now = Date.now()
  const sameFile = cached != null && previewIdentity(cached.url) === previewIdentity(fresh)
  const stale = cached != null && isHtmlPreview(fresh) && now - cached.at > HTML_URL_REFRESH_MS
  if (sameFile && !stale) return cached.url
  cache.set(key, { url: fresh, at: now })
  return fresh
}

/** A slide to show in a deck, asked for from outside it; `seq` counts the requests from 1. */
export interface PendingReveal { deckId: string; slug: string; seq: number }

/** Extract deckId from hash, stripping any path prefix like "decks/" and query params. */
function parseDeckIdFromHash(hash: string): string {
  const raw = hash.replace("#", "").split("?")[0]
  return raw.replace(/^decks\//, "") || ""
}

/** Extract slide= param from hash if present. */
function parseSlideFromHash(hash: string): string {
  const match = hash.match(/[?&]slide=([^&]+)/)
  return match ? match[1] : ""
}

export function useWorkspace(
  idToken: string | undefined,
  isAuthenticated: boolean,
) {
  const [deck, setDeck] = useState<DeckDetail | null>(null)
  const [createdDeckId, setCreatedDeckId] = useState<string | null>(null)
  // Readings of this deck that failed one after the other before the first one that worked, and
  // why the last one failed (the deck surface says it could not be read after five).
  const [loadFailures, setLoadFailures] = useState(0)
  const [loadError, setLoadError] = useState("")
  const reloadRef = useRef<() => void>(() => {})
  const [chatOpen, setChatOpen] = useState(false)
  // A slide asked for from outside the deck (a search result): kept until the deck surface has
  // handled it, so it outlives a deck that is not read yet and a preview that is not mounted.
  const [pendingReveal, setPendingReveal] = useState<PendingReveal | null>(null)
  const revealSeq = useRef(0)

  /* ── Hash routing ── */
  const [activeDeckId, setActiveDeckId] = useState<string | null>(null)

  // Restore hash if cleared externally (e.g. OIDC library)
  useEffect(() => {
    if (activeDeckId && !window.location.hash) {
      window.history.replaceState(null, "", `#${activeDeckId}`)
    }
  }, [activeDeckId])

  // The hash is read after mount, not in the initial state: the prerendered page has no
  // hash, so reading it during the first render would not match the server markup.
  // A deck hash opens the chat (the deck's saved conversation), as openDeck does, so a
  // reload or a direct /decks/#<id> link shows the conversation as a click in the list does.
  useEffect(() => {
    const deckId = parseDeckIdFromHash(window.location.hash)
    if (deckId) {
      setActiveDeckId(deckId)
      if (deckId !== "new" && window.innerWidth >= MOBILE_BREAKPOINT) setChatOpen(true)
    }
    const onHashChange = () => {
      const deckId = parseDeckIdFromHash(window.location.hash)
      if (!deckId) return
      setActiveDeckId(deckId)
      setPendingReveal((pending) => (pending && pending.deckId !== deckId ? null : pending))
    }
    window.addEventListener("hashchange", onHashChange)
    return () => window.removeEventListener("hashchange", onHashChange)
  }, [])

  /* ── Data loading: workspace polling with exponential backoff ── */
  const pollTimeoutRef = useRef<ReturnType<typeof setTimeout> | null>(null)
  const prevSlideKeyRef = useRef<string>("")
  const stablePreviewUrls = useRef<Map<string, StableUrl>>(new Map())
  const prevDeckSnapshotRef = useRef<string>("")

  useEffect(() => {
    // Clear stale deck when switching to a different deck or entering "new" mode
    const deckIdToLoad = activeDeckId === "new" ? createdDeckId : activeDeckId
    if (!activeDeckId) {
      setDeck(null)
      return
    }
    if (activeDeckId === "new" && !createdDeckId) {
      // "new" deck with no ID yet — show blank state immediately
      setDeck(null)
      return
    }
    setDeck((prev) => {
      if (!prev) return prev
      const prevId = prev.deckId
      if (deckIdToLoad && prevId !== deckIdToLoad) return null
      return prev
    })

    /** Backoff intervals: 1s → 2s → 4s → 6s (then stay at 6s). */
    const INTERVALS = [1000, 2000, 4000, 6000]
    let step = 0

    let cancelled = false
    // Another deck: its readings are counted from nothing.
    let loaded = false
    let failures = 0
    let reading = false
    setLoadFailures(0)
    setLoadError("")

    async function poll() {
      if (cancelled || !idToken || !deckIdToLoad || deckIdToLoad === "__polling__") {
        if (!cancelled) scheduleNext()
        return
      }
      reading = true
      try {
        const data = await getDeck(deckIdToLoad, idToken)
        if (cancelled) return
        // Detect slide changes (added/removed/preview updated)
        const slideKey = data.slides.map((s) => {
          const base = s.previewUrl ? previewIdentity(s.previewUrl) : ""
          return `${s.slug}:${base}`
        }).join("|")
        if (slideKey !== prevSlideKeyRef.current) {
          prevSlideKeyRef.current = slideKey
          step = 0 // reset to fast polling on change
        }
        // Stabilise presigned URLs to prevent unnecessary image re-downloads.
        // Update cache when the underlying S3 key changes (epoch in path).
        const cache = stablePreviewUrls.current
        for (const s of data.slides) {
          if (s.previewUrl) {
            s.previewUrl = stabilise(cache, s.slug, s.previewUrl)
          } else {
            cache.delete(s.slug)
          }
          // Stabilise composeUrl with same pattern as previewUrl
          if (s.composeUrl) s.composeUrl = stabilise(cache, `${s.slug}:compose`, s.composeUrl)
          // HTML block documents: re-signed before they expire, like the HTML deck view
          if (s.blockUrls) s.blockUrls = s.blockUrls.map((u, i) => u && stabilise(cache, `${s.slug}:block:${i}`, u))
        }
        // Stabilise defsUrl and (HTML decks) the in-app view URL
        if (data.defsUrl) data.defsUrl = stabilise(cache, "__defs__", data.defsUrl)
        if (data.htmlUrl) data.htmlUrl = stabilise(cache, "__html__", data.htmlUrl)
        // Skip the state update when nothing changed — URLs are stabilised
        // above, so an identical snapshot means an identical render. Polling
        // runs every 1-6s; without this every poll re-renders the deck surface.
        // Note: string comparison assumes the API returns keys in a stable
        // order (same endpoint, same serializer). A key-order change would
        // only cause an extra render, never a missed update.
        const snapshot = JSON.stringify(data)
        if (snapshot !== prevDeckSnapshotRef.current) {
          prevDeckSnapshotRef.current = snapshot
          setDeck(data)
        }
        if (!loaded) {
          loaded = true
          failures = 0
          setLoadFailures(0)
          setLoadError("")
        }
      } catch (error) {
        // The deck may not exist yet. Once it was read, a failure waits silently for the next poll.
        if (cancelled) return
        if (!loaded) {
          failures += 1
          setLoadFailures(failures)
          setLoadError(error instanceof Error ? error.message : String(error ?? ""))
        }
      } finally {
        reading = false
      }
      if (!cancelled) scheduleNext()
    }

    reloadRef.current = () => {
      // A reading under way is the one asked for: its answer comes soon.
      if (cancelled || reading) return
      if (pollTimeoutRef.current) clearTimeout(pollTimeoutRef.current)
      step = 0
      void poll()
    }

    function scheduleNext() {
      const delay = INTERVALS[Math.min(step, INTERVALS.length - 1)]
      step++
      pollTimeoutRef.current = setTimeout(poll, delay)
    }

    if (isAuthenticated) {
      prevSlideKeyRef.current = ""
      prevDeckSnapshotRef.current = ""
      stablePreviewUrls.current.clear()
      poll() // immediate first fetch
    }

    return () => {
      cancelled = true
      if (pollTimeoutRef.current) clearTimeout(pollTimeoutRef.current)
    }
  }, [isAuthenticated, idToken, activeDeckId, createdDeckId])

  /* ── Navigation callbacks ── */
  const navigateToList = useCallback(() => {
    setActiveDeckId(null)
    setPendingReveal(null)
    window.location.hash = ""
  }, [])

  const openDeck = useCallback((deckIdOrHash: string) => {
    const slug = parseSlideFromHash("?" + deckIdOrHash.split("?")[1] || "")
    const deckId = deckIdOrHash.split("?")[0]
    window.location.hash = deckId
    setPendingReveal(slug ? { deckId, slug, seq: ++revealSeq.current } : null)
    setChatOpen(true)
  }, [])

  /** The surface handled that request: forget it, unless a newer one has come since. */
  const clearPendingReveal = useCallback((seq: number) => {
    setPendingReveal((pending) => (pending?.seq === seq ? null : pending))
  }, [])

  const handleDeckCreated = useCallback((signal: string) => {
    if (createdDeckId === signal) return
    setCreatedDeckId(signal)
    window.location.hash = signal
  }, [createdDeckId])

  /* ── Derived state ── */
  const isWorkspace = activeDeckId !== null
  const isNew = activeDeckId === "new"
  const isOwner = deck?.role === "owner" || deck?.role === undefined
  const canChat = isOwner || isNew
  const hasSlides = deck && deck.slides.some((s) => s.previewUrl || s.composeUrl)
  /** Read the deck again now (the deck surface's Reload). */
  const reload = useCallback(() => reloadRef.current(), [])

  return {
    activeDeckId, deck, setDeck, createdDeckId,
    chatOpen, setChatOpen,
    isWorkspace, isNew, isOwner, canChat, hasSlides,
    navigateToList, openDeck, handleDeckCreated,
    pendingReveal, clearPendingReveal,
    loadFailures, loadError, reload,
  }
}
