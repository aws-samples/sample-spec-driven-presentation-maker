// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * The surface's keys (design §6.4): one `keydown` listener on the document per surface, taken
 * only while the focus is inside the surface's root or on the page's body, and not at all while
 * the surface is not on screen (`placement.active` false) or collapsed. The panels register
 * what they do with a key (`useSurfaceKeys`); the handlers run in the order they were
 * registered until one calls `preventDefault`. Each handler still decides whether a key is
 * its own (a field, the tab being shown).
 *
 * A panel drawn alone (a test, without the surface's root) listens by itself, with the same
 * rule and its own element (`scope`), or any surface root when it has none, in place of the root.
 *
 * Code inside a surface with a listener of its own (the comment tool's keys, which other
 * pages use outside any surface) asks the surface's rule through `useSurfaceKeyGate`.
 */

"use client"

import { createContext, useContext, useEffect, useMemo, useRef, type ReactNode, type RefObject } from "react"

export interface SurfaceKey {
  event: KeyboardEvent
  /** The element the key went to (the one with focus); null when it is the body. */
  active: HTMLElement | null
}

export type SurfaceKeyHandler = (key: SurfaceKey) => void

interface KeysContextValue {
  add(handler: RefObject<SurfaceKeyHandler>): () => void
  /** Whether the surface takes this key: it is enabled and the focus is inside its root or on the body. */
  gate(event: KeyboardEvent): boolean
}

const KeysContext = createContext<KeysContextValue | null>(null)

/** Where the key was pressed: the element it went to (the one with focus), null for the body. */
const focused = (event: KeyboardEvent): { active: HTMLElement | null; onBody: boolean } => {
  const target = event.target instanceof HTMLElement ? event.target : null
  const active = target && target !== document.body ? target : document.activeElement instanceof HTMLElement ? document.activeElement : null
  const onBody = !active || active === document.body
  return { active: onBody ? null : active, onBody }
}

function run(event: KeyboardEvent, active: HTMLElement | null, handlers: Iterable<RefObject<SurfaceKeyHandler>>) {
  for (const handler of handlers) {
    if (event.defaultPrevented) return
    handler.current?.({ event, active })
  }
}

export function SurfaceKeysProvider({ root, enabled, children }: { root: RefObject<HTMLElement | null>; enabled: boolean; children: ReactNode }) {
  const handlers = useRef(new Set<RefObject<SurfaceKeyHandler>>())
  const on = useRef(enabled)
  useEffect(() => { on.current = enabled }, [enabled])
  const gate = useMemo(() => (event: KeyboardEvent) => {
    const element = root.current
    if (!on.current || !element) return false
    const { active, onBody } = focused(event)
    return onBody || element.contains(active)
  }, [root])
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (!gate(event)) return
      run(event, focused(event).active, [...handlers.current])
    }
    document.addEventListener("keydown", onKey)
    return () => document.removeEventListener("keydown", onKey)
  }, [gate])
  const value = useMemo<KeysContextValue>(() => ({
    add: (handler) => {
      handlers.current.add(handler)
      return () => { handlers.current.delete(handler) }
    },
    gate,
  }), [gate])
  return <KeysContext.Provider value={value}>{children}</KeysContext.Provider>
}

/** The surface's rule for a key (see `SurfaceKeysProvider`); null outside a surface. */
export function useSurfaceKeyGate(): ((event: KeyboardEvent) => boolean) | null {
  return useContext(KeysContext)?.gate ?? null
}

/** Takes the surface's keys with `handler` while `enabled` (default true). */
export function useSurfaceKeys(handler: SurfaceKeyHandler, options: { enabled?: boolean; scope?: RefObject<HTMLElement | null> } = {}) {
  const { enabled = true, scope } = options
  const context = useContext(KeysContext)
  const latest = useRef(handler)
  useEffect(() => { latest.current = handler })
  useEffect(() => {
    if (!enabled) return
    if (context) return context.add(latest)
    const onKey = (event: KeyboardEvent) => {
      const { active, onBody } = focused(event)
      const inside = scope?.current ? scope.current.contains(active) : !!active?.closest("[data-deck-surface]")
      if (!onBody && !inside) return
      run(event, active, [latest])
    }
    document.addEventListener("keydown", onKey)
    return () => document.removeEventListener("keydown", onKey)
  }, [enabled, context, scope])
}
