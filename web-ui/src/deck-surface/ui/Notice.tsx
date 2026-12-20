// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * Notice — the surface's own place for what just happened: a result, a failure, and the one
 * thing to do about it (Undo, Retry).
 *
 * `NoticeProvider` goes inside the surface's root, around its content, and draws the notices
 * after that content, never in `document.body`: at the bottom of the part of the root that is
 * on screen, 12 px up, centred, at most 420 px wide. They hang from an anchor of no height
 * that follows the content, so the root is a column its content fills (or a block as tall as
 * its content) and need not be positioned; nothing is in the document while there is nothing
 * to say. Parts of the surface call `useNotice()`; a part outside the provider that hands
 * notices in (the comment tool's provider, while it sits above the surface) uses the
 * provider's ref.
 *
 * At most three at a time, the newest at the bottom. A notice without a button leaves after
 * 4 s, one with a button after 6 s, an error stays until it is closed (× or the function
 * `notify` returned). A notice does not leave while the pointer is on it or focus is in it.
 * A notice never takes focus.
 *
 * Reading aloud: two visually hidden live regions are always in the document (a region added
 * together with its text is not read by every screen reader), `role="status"` for info and
 * success and `role="alert"` for an error; each notice's text is written into its region when
 * it is shown. The rows drawn on screen carry no role.
 */

"use client"

import { createContext, useCallback, useContext, useEffect, useImperativeHandle, useMemo, useRef, useState } from "react"
import type { ReactNode, Ref } from "react"
import { useTranslations } from "next-intl"
import { Check, CircleAlert, X } from "lucide-react"
import { useVisibleBand } from "@/deck-surface/state/visibleBand"

export interface SurfaceNotice {
  kind: "info" | "success" | "error"
  text: string
  /** One button. The notice closes when it is pressed. */
  action?: { label: string; run(): void }
  /** ms the notice stays; the default is 4 s without a button, 6 s with one, and no end for an error. */
  duration?: number
  /** Called once when the notice goes away, whatever took it away. */
  onClose?(): void
}

/** Shows a notice; the returned function takes it away early. */
export type Notify = (notice: SurfaceNotice) => () => void

export interface NoticeHandle { notify: Notify }

export const NOTICE_MAX = 3
export const NOTICE_MS = 4000
export const NOTICE_ACTION_MS = 6000
/** Space between the notices and the bottom of the visible part of the surface. */
const NOTICE_LIFT_PX = 12

/** How long a notice stays, in ms; null for one that stays until it is closed. */
function staysFor({ kind, action, duration }: SurfaceNotice): number | null {
  return duration ?? (kind === "error" ? null : action ? NOTICE_ACTION_MS : NOTICE_MS)
}

/**
 * `notify` where there is nowhere to show a notice: nothing is drawn, but the notice still
 * ends when its time is up or when it is taken away, so its owner hears `onClose` as always.
 */
export const unseenNotify: Notify = (notice) => {
  let open = true
  let timer: ReturnType<typeof setTimeout> | undefined
  const close = () => {
    if (!open) return
    open = false
    clearTimeout(timer)
    notice.onClose?.()
  }
  const stays = staysFor(notice)
  if (stays !== null) timer = setTimeout(close, stays)
  return close
}

const NoticeContext = createContext<Notify | null>(null)

/** The surface's `notify`; outside a NoticeProvider nothing is shown (`unseenNotify`). */
export function useNotice(): Notify {
  return useContext(NoticeContext) ?? unseenNotify
}

interface Shown { id: number; notice: SurfaceNotice }

export interface NoticeProviderProps {
  /**
   * Whether the root can be taller than what shows it (an inline view): the notices then
   * follow the part of the root that is on screen, and the root must be a positioned element.
   * A root its parent sizes needs no measuring.
   */
  followVisible?: boolean
  ref?: Ref<NoticeHandle>
  children: ReactNode
}

export function NoticeProvider({ followVisible = false, ref, children }: NoticeProviderProps) {
  const [shown, setShown] = useState<Shown[]>([])
  // The last notice of each kind of region, by id: a new node for each, so the same words are read again.
  const [spoken, setSpoken] = useState<{ status: Shown | null; alert: Shown | null }>({ status: null, alert: null })
  // The list as of now, for calls between renders; a notice's onClose runs once, outside any state updater.
  const list = useRef<Shown[]>([])
  const nextId = useRef(0)

  const close = useCallback((id: number) => {
    const item = list.current.find(s => s.id === id)
    if (!item) return
    list.current = list.current.filter(s => s.id !== id)
    setShown(list.current)
    item.notice.onClose?.()
  }, [])

  const notify = useCallback<Notify>((notice) => {
    const id = ++nextId.current
    const next = [...list.current, { id, notice }]
    const dropped = next.splice(0, Math.max(0, next.length - NOTICE_MAX))
    list.current = next
    setShown(next)
    setSpoken((was) => (notice.kind === "error" ? { ...was, alert: { id, notice } } : { ...was, status: { id, notice } }))
    for (const item of dropped) item.notice.onClose?.()
    return () => close(id)
  }, [close])

  useImperativeHandle(ref, () => ({ notify }), [notify])
  // Going away with notices still up: their owners hear it like any other close.
  useEffect(() => () => {
    const left = list.current
    list.current = []
    for (const item of left) item.notice.onClose?.()
  }, [])

  return (
    <NoticeContext.Provider value={notify}>
      {children}
      <div className="sr-only" data-surface-live="">
        <div role="status">{spoken.status && <span key={spoken.status.id}>{spoken.status.notice.text}</span>}</div>
        <div role="alert">{spoken.alert && <span key={spoken.alert.id}>{spoken.alert.notice.text}</span>}</div>
      </div>
      <NoticeStack shown={shown} followVisible={followVisible} onClose={close} />
    </NoticeContext.Provider>
  )
}

function NoticeStack({ shown, followVisible, onClose }: { shown: Shown[]; followVisible: boolean; onClose: (id: number) => void }) {
  // The anchor follows the root's content (and the live regions, which take no room), so it is at the root's bottom edge; the root is its parent.
  const [anchor, setAnchor] = useState<HTMLDivElement | null>(null)
  const band = useVisibleBand(anchor?.parentElement ?? null, followVisible)
  // How far the bottom of the visible part is above the root's bottom edge.
  const hidden = band ? Math.max(0, band.height - band.bottom) : 0
  const style = useMemo(() => (hidden > 0 ? { bottom: `${hidden + NOTICE_LIFT_PX}px` } : undefined), [hidden])

  // Nothing is in the document while there is nothing to say.
  if (shown.length === 0) return null
  return (
    <div ref={setAnchor} className="surface-notice-anchor">
      <div className="surface-notices" data-surface-notices style={style}>
        {shown.map(({ id, notice }) => (
          <NoticeRow key={id} notice={notice} onClose={() => onClose(id)} />
        ))}
      </div>
    </div>
  )
}

function NoticeRow({ notice, onClose }: { notice: SurfaceNotice; onClose: () => void }) {
  const t = useTranslations("deckSurface.notice")
  const { kind, text, action } = notice
  // Held by this notice alone: the state goes with it, so a notice that leaves under the pointer holds nothing.
  const [hovered, setHovered] = useState(false)
  const [focused, setFocused] = useState(false)
  const held = hovered || focused
  const stays = staysFor(notice)
  const closeRef = useRef(onClose)
  useEffect(() => { closeRef.current = onClose })

  // The time starts over when the pointer and focus have left.
  useEffect(() => {
    if (stays === null || held) return
    const timer = setTimeout(() => closeRef.current(), stays)
    return () => clearTimeout(timer)
  }, [stays, held])

  return (
    <div
      data-surface="notice"
      data-surface-notice={kind}
      onPointerEnter={() => setHovered(true)}
      onPointerLeave={() => setHovered(false)}
      onFocus={() => setFocused(true)}
      onBlur={(e) => { if (!e.currentTarget.contains(e.relatedTarget)) setFocused(false) }}
      className="surface-notice flex items-center gap-2.5 rounded-lg border border-border-hover bg-popover py-1.5 pl-3 pr-1.5 text-sm text-popover-foreground shadow-[var(--shadow-float)]"
    >
      {kind === "error" && <CircleAlert className="h-4 w-4 flex-none text-danger-text" aria-hidden />}
      {kind === "success" && <Check className="h-4 w-4 flex-none text-foreground-muted" aria-hidden />}
      <span className="min-w-0 py-0.5 leading-snug">{text}</span>
      {action && (
        <button
          type="button"
          className="inline-flex h-7 flex-none items-center rounded-md border border-border-hover px-2.5 text-sm font-semibold text-foreground transition-colors hover:bg-background-hover focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
          onClick={() => { action.run(); onClose() }}
        >
          {action.label}
        </button>
      )}
      {kind === "error" && (
        <button
          type="button"
          aria-label={t("dismiss")}
          title={t("dismiss")}
          className="inline-flex h-7 w-7 flex-none items-center justify-center rounded-md text-foreground-muted transition-colors hover:bg-background-hover hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
          onClick={onClose}
        >
          <X className="h-4 w-4" aria-hidden />
        </button>
      )}
    </div>
  )
}
