// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * useSlideContents — what the stage and the thumbnails draw, read through `loadSlide` once per
 * slide and stamp.
 *
 * The stage's slide is read at once (`load`). Thumbnails are read one at a time, in the order
 * they came into view (`queue`), and only while the panel is shown. A slide and stamp is read
 * once: a failure stays until its stamp changes or the reader presses retry. At most 60 are
 * kept; the oldest goes first.
 */

import { useCallback, useEffect, useMemo, useRef, useState } from "react"
import type { DeckPorts, SlideContent } from "@/deck-surface/ports"

export const CONTENTS_KEPT = 60

export type ContentEntry =
  | { status: "loading" }
  | { status: "ready"; content: SlideContent }
  | { status: "failed"; message: string }

export interface SlideContents {
  /** What is known of this slide and stamp; undefined when it was never asked for. */
  get(slug: string, stamp: string): ContentEntry | undefined
  /** Read it now (the stage). */
  load(slug: string, stamp: string): void
  /** Read it when the thumbnails before it are read. */
  queue(slug: string, stamp: string): void
  /** It left the view before its turn. */
  unqueue(slug: string, stamp: string): void
  /** Read a failed one again. */
  retry(slug: string, stamp: string): void
}

const keyOf = (slug: string, stamp: string) => `${slug}\n${stamp}`

export function useSlideContents(loadSlide: DeckPorts["loadSlide"], active: boolean): SlideContents {
  const cache = useRef(new Map<string, ContentEntry>())
  const waiting = useRef<{ key: string; slug: string; stamp: string }[]>([])
  const busy = useRef(false)
  const live = useRef(true)
  const activeRef = useRef(active)
  const loadRef = useRef(loadSlide)
  const [, setVersion] = useState(0)
  const changed = useCallback(() => setVersion((n) => n + 1), [])

  useEffect(() => {
    live.current = true
    return () => { live.current = false }
  }, [])
  useEffect(() => { loadRef.current = loadSlide })

  const put = useCallback((key: string, entry: ContentEntry) => {
    const map = cache.current
    map.delete(key)
    map.set(key, entry)
    while (map.size > CONTENTS_KEPT) {
      const oldest = map.keys().next().value as string
      map.delete(oldest)
    }
  }, [])

  const read = useCallback((slug: string, stamp: string, then?: () => void) => {
    const key = keyOf(slug, stamp)
    put(key, { status: "loading" })
    changed()
    loadRef.current(slug, stamp).then(
      (content) => ({ status: "ready", content }) as ContentEntry,
      (err: unknown) => ({ status: "failed", message: err instanceof Error ? err.message : String(err) }) as ContentEntry,
    ).then((entry) => {
      if (!live.current) return
      // A slide dropped from the cache while it was read is not put back.
      if (cache.current.get(key)?.status === "loading") put(key, entry)
      changed()
      then?.()
    })
  }, [put, changed])

  const pump = useCallback(function pump() {
    if (busy.current || !activeRef.current) return
    let next = waiting.current.shift()
    while (next && cache.current.has(next.key)) next = waiting.current.shift()
    if (!next) return
    busy.current = true
    read(next.slug, next.stamp, () => {
      busy.current = false
      pump()
    })
  }, [read])

  useEffect(() => {
    activeRef.current = active
    if (active) pump()
  }, [active, pump])

  return useMemo<SlideContents>(() => ({
    get: (slug, stamp) => cache.current.get(keyOf(slug, stamp)),
    load: (slug, stamp) => {
      if (!cache.current.has(keyOf(slug, stamp))) read(slug, stamp)
    },
    queue: (slug, stamp) => {
      const key = keyOf(slug, stamp)
      if (cache.current.has(key) || waiting.current.some((w) => w.key === key)) return
      waiting.current.push({ key, slug, stamp })
      pump()
    },
    unqueue: (slug, stamp) => {
      const key = keyOf(slug, stamp)
      waiting.current = waiting.current.filter((w) => w.key !== key)
    },
    retry: (slug, stamp) => {
      if (cache.current.get(keyOf(slug, stamp))?.status === "failed") read(slug, stamp)
    },
  }), [read, pump])
}
