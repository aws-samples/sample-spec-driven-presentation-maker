// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * Whether the surface is wide enough to read as a page (`wide`): the root's `data-layout`,
 * "wide" or "compact". Three things read it, by that attribute and not by a container query
 * (a switch where the wider form is the taller one would chase an inline frame's height):
 * the art direction's height in `content`, the size of its sample grid in `content`, and the
 * number of columns of the style gallery.
 *
 * In `fill` (the Web UI's page) the surface measures its own root; in `content` the outer
 * part says (`placement.wide`).
 */

import { useEffect, useState, type RefObject } from "react"

export type SurfaceLayout = "wide" | "compact"

/** The root's width from which the surface reads as a page. */
export const WIDE_MIN_PX = 1024

export const layoutOf = (width: number): SurfaceLayout => (width >= WIDE_MIN_PX ? "wide" : "compact")

/** The layout of the element `ref` holds (the surface's root), followed as it is resized. */
export function useSurfaceLayout(ref: RefObject<HTMLElement | null>): SurfaceLayout {
  const [layout, setLayout] = useState<SurfaceLayout>("compact")
  useEffect(() => {
    const el = ref.current
    if (!el) return
    setLayout(layoutOf(el.getBoundingClientRect().width))
    if (typeof ResizeObserver === "undefined") return
    const observer = new ResizeObserver(([entry]) => setLayout(layoutOf(entry.contentRect.width)))
    observer.observe(el)
    return () => observer.disconnect()
  }, [ref])
  return layout
}
