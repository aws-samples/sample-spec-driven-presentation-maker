// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * The part of the surface that is on screen, from top to bottom: where a notice goes.
 *
 * A surface whose height the parent decides (`fill`) is on screen whole, and nothing is
 * measured. A surface as tall as its content (`content`, an inline view) can be taller than
 * the window that shows it, and inside a sandboxed frame it cannot ask the host how far it is
 * scrolled. So it lays strips of `STRIP_PX` down its root and lets an IntersectionObserver
 * with no root (the top-level viewport, also from inside a frame) say which of them are on
 * screen. Until the observer has answered, the band is unknown (null) and the notice sits at
 * the root's bottom edge.
 */

import { useEffect, useState } from "react"

/** The visible part as offsets from the top of the surface's root, and the root's height, in px. */
export interface Band { top: number; bottom: number; height: number }

export const STRIP_PX = 64
export const MAX_STRIPS = 200
/** A strip reports when the share of it on screen crosses one of these, so the band is at most 16 px off. */
export const THRESHOLDS = [0, 0.25, 0.5, 0.75, 1]

/** How many strips cover a root `height` px tall. */
export function stripCount(height: number): number {
  if (!(height > 0)) return 0
  return Math.min(MAX_STRIPS, Math.ceil(height / STRIP_PX))
}

/**
 * The band covered by the visible parts of the strips. `visible` holds, per strip that is on
 * screen, the top and bottom of its visible part in viewport px; `root` is the root's top in
 * the same coordinates and its height. null when no strip is on screen.
 */
export function bandOf(visible: Iterable<{ top: number; bottom: number }>, root: { top: number; height: number }): Band | null {
  let top = Infinity
  let bottom = -Infinity
  for (const part of visible) {
    if (!(part.bottom > part.top)) continue
    top = Math.min(top, part.top)
    bottom = Math.max(bottom, part.bottom)
  }
  return bottom > top ? { top: top - root.top, bottom: bottom - root.top, height: root.height } : null
}

/**
 * Watch which part of `root` is on screen and report it on every change. `root` must be a
 * positioned element (the strips are laid from its top). Returns the function that stops watching. Where there is no
 * IntersectionObserver nothing is reported.
 */
export function observeVisibleBand(root: HTMLElement, onBand: (band: Band | null) => void): () => void {
  if (typeof IntersectionObserver === "undefined" || typeof ResizeObserver === "undefined") return () => {}
  const host = root.ownerDocument.createElement("div")
  host.setAttribute("aria-hidden", "true")
  host.dataset.surfaceBand = ""
  Object.assign(host.style, { position: "absolute", inset: "0", pointerEvents: "none", visibility: "hidden", overflow: "hidden" })
  root.appendChild(host)

  const visible = new Map<Element, { top: number; bottom: number }>()
  const report = () => onBand(bandOf(visible.values(), root.getBoundingClientRect()))
  const watcher = new IntersectionObserver((entries) => {
    for (const entry of entries) {
      if (entry.isIntersecting) visible.set(entry.target, { top: entry.intersectionRect.top, bottom: entry.intersectionRect.bottom })
      else visible.delete(entry.target)
    }
    report()
  }, { threshold: THRESHOLDS })

  const lay = () => {
    const wanted = stripCount(root.offsetHeight)
    while (host.childElementCount > wanted) {
      const last = host.lastElementChild as Element
      watcher.unobserve(last)
      visible.delete(last)
      last.remove()
    }
    while (host.childElementCount < wanted) {
      const strip = root.ownerDocument.createElement("div")
      Object.assign(strip.style, { position: "absolute", left: "0", width: "1px", top: `${host.childElementCount * STRIP_PX}px`, height: `${STRIP_PX}px` })
      host.appendChild(strip)
      watcher.observe(strip)
    }
  }
  // A root that changed height has another bottom edge, whichever strips are on screen.
  const sizes = new ResizeObserver(() => { lay(); report() })
  sizes.observe(root)
  lay()

  return () => {
    sizes.disconnect()
    watcher.disconnect()
    host.remove()
  }
}

/** The band of `root` that is on screen while `measured` is true; null when it is unknown or not measured. */
export function useVisibleBand(root: HTMLElement | null, measured: boolean): Band | null {
  const [band, setBand] = useState<Band | null>(null)
  useEffect(() => {
    if (!root || !measured) return
    return observeVisibleBand(root, setBand)
  }, [root, measured])
  return measured ? band : null
}
