// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * A drag from one element with the pointer: `pointerdown` captures the pointer, the drag
 * starts once it has moved `threshold` px (4 by default; a press without moving is a click),
 * `pointerup` ends it, and Esc, `pointercancel` or a lost capture cancel it.
 *
 * Spread `onPointerDown` on the element to drag by (a row's grip). Points are the pointer's
 * client coordinates and how far it has moved since the press.
 */

"use client"

import { useCallback, useEffect, useRef, useState } from "react"
import type { PointerEvent as ReactPointerEvent } from "react"

export interface DragPoint { x: number; y: number; dx: number; dy: number }

export interface PointerDragOptions {
  threshold?: number
  onStart?(point: DragPoint): void
  onMove?(point: DragPoint): void
  onEnd?(point: DragPoint): void
  onCancel?(): void
}

export interface PointerDrag {
  onPointerDown(event: ReactPointerEvent<HTMLElement>): void
  /** True from the start (past the threshold) to the end or cancel. */
  dragging: boolean
}

export const DRAG_THRESHOLD_PX = 4

export function usePointerDrag(options: PointerDragOptions): PointerDrag {
  const optionsRef = useRef(options)
  useEffect(() => { optionsRef.current = options })
  const [dragging, setDragging] = useState(false)
  const stopRef = useRef<(() => void) | null>(null)

  // Going away mid-drag: let go of the listeners, without telling anyone.
  useEffect(() => () => stopRef.current?.(), [])

  const onPointerDown = useCallback((event: ReactPointerEvent<HTMLElement>) => {
    if (event.button !== 0 || stopRef.current) return
    const element = event.currentTarget
    const pointerId = event.pointerId
    const startX = event.clientX
    const startY = event.clientY
    const threshold = optionsRef.current.threshold ?? DRAG_THRESHOLD_PX
    let started = false
    try { element.setPointerCapture(pointerId) } catch { /* not supported */ }

    const point = (e: PointerEvent): DragPoint => ({ x: e.clientX, y: e.clientY, dx: e.clientX - startX, dy: e.clientY - startY })
    const stop = () => {
      stopRef.current = null
      element.removeEventListener("pointermove", onMove)
      element.removeEventListener("pointerup", onUp)
      element.removeEventListener("pointercancel", onCancel)
      element.removeEventListener("lostpointercapture", onCancel)
      document.removeEventListener("keydown", onKey, true)
      try { if (element.hasPointerCapture?.(pointerId)) element.releasePointerCapture(pointerId) } catch { /* not supported */ }
      if (started) setDragging(false)
    }
    const onMove = (e: PointerEvent) => {
      if (e.pointerId !== pointerId) return
      const p = point(e)
      if (!started) {
        if (Math.hypot(p.dx, p.dy) < threshold) return
        started = true
        setDragging(true)
        optionsRef.current.onStart?.(p)
      }
      optionsRef.current.onMove?.(p)
    }
    const onUp = (e: PointerEvent) => {
      if (e.pointerId !== pointerId) return
      const wasStarted = started
      stop()
      if (wasStarted) optionsRef.current.onEnd?.(point(e))
    }
    const onCancel = () => {
      const wasStarted = started
      stop()
      if (wasStarted) optionsRef.current.onCancel?.()
    }
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return
      // Esc cancels the drag and nothing else (the drawer stays open).
      if (started) {
        e.preventDefault()
        e.stopPropagation()
      }
      onCancel()
    }

    element.addEventListener("pointermove", onMove)
    element.addEventListener("pointerup", onUp)
    element.addEventListener("pointercancel", onCancel)
    element.addEventListener("lostpointercapture", onCancel)
    document.addEventListener("keydown", onKey, true)
    stopRef.current = stop
  }, [])

  return { onPointerDown, dragging }
}
