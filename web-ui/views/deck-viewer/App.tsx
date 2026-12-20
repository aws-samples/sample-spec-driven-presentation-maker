// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * The deck viewer: what the host knows (host.ts) turned into the deck surface's props. The
 * words of a failure are made here on every render, from its kind and reason, so they follow
 * the language the reader chooses (design §2.6 step 7). The ports are made again only when the
 * deck, `writable` or `open` change; they read the language and the latest reading when used.
 */

import { useCallback, useMemo, useSyncExternalStore } from "react"
import { createTranslator, useTranslations } from "next-intl"
import type { DeckRead, Placement, SurfaceState } from "@/deck-surface"
import type { Failure, Host } from "./host"
import { MESSAGES } from "./messages"
import { PendingSurface } from "./PendingSurface"
import { reasonOf, viewPorts, type Words } from "./ports"
import { ViewChrome } from "./ViewChrome"

export function App({ host }: { host: Host }) {
  const state = useSyncExternalStore(host.subscribe, host.getSnapshot)
  const t = useTranslations("mcpViews.deckViewer")
  const say: Words = (key, values) => t(key, values)
  // The ports outlive a render: they say their words in the language in force when they fail.
  const text = useCallback<Words>((key, values) => {
    const { locale } = host.getSnapshot()
    return createTranslator({ locale, messages: MESSAGES[locale], namespace: "mcpViews.deckViewer" })(key, values)
  }, [host])
  const deck = state.read.status === "ready" ? state.read.deck : null

  const deckId = state.deckId ?? ""
  const writable = deck?.writable ?? false
  const openFile = deck?.open?.file
  const openFolder = deck?.open?.folder
  const ports = useMemo(() => viewPorts(host.call, {
    deckId,
    writable,
    open: openFile === undefined || openFolder === undefined ? null : { file: openFile, folder: openFolder },
    built: (slug) => {
      const now = host.getSnapshot().read
      return now.status === "ready" ? now.deck.snapshot.slides.find((s) => s.slug === slug)?.built ?? null : null
    },
  }, { sendMessage: host.sendMessage, words: text }), [host, deckId, writable, openFile, openFolder, text])

  const onState = useCallback((surface: SurfaceState) => host.setHeld(surface.dragging), [host])

  function failed(failure: Failure): string {
    const reason = reasonOf(failure.error, say)
    switch (failure.kind) {
      case "toolResult": return reason
      case "couldNotStart": return t("couldNotStart", { reason })
      case "noDeckPassed": return t("noDeckPassed")
      case "noToolCalls": return t("noToolCalls")
      case "loadFailed": return t("couldNotLoadDeck", { reason })
    }
  }

  let read: DeckRead = { status: "loading" }
  if (state.read.status === "failed") {
    const failure = state.read.failure
    read = { status: "failed", message: failed(failure), ...(failure.retry ? { retry: host.reload } : {}) }
  } else if (state.read.status === "ready") {
    const problem = state.read.problem
    read = {
      status: "ready",
      deck: state.read.deck.snapshot,
      ...(problem?.kind === "stale" ? { problem: { kind: "stale", message: t("followingTrouble") } } : {}),
      ...(problem?.kind === "stopped" ? { problem: { kind: "stopped", message: t("followingStopped"), retry: host.reload } } : {}),
    }
  }

  const active = state.seen && !state.collapsed
  const placement: Placement = state.full
    ? { height: "fill", active }
    : { height: "content", wide: state.wide, collapsed: state.collapsed, active }

  return (
    <PendingSurface
      read={read}
      ports={ports}
      placement={placement}
      initialTab={state.initialTab}
      headerSlot={
        <ViewChrome host={host} canReload={state.canReload} languageChoice={state.languageChoice} themeChoice={state.themeChoice} />
      }
      onState={onState}
      onExpandRequest={host.expand}
    />
  )
}
