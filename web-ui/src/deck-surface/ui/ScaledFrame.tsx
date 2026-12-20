// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * ScaledFrame — one slide of a style (a card's cover, a sample of the art direction, a slide of
 * a style's preview): its document at 1920 × 1080 in a `SandboxFrame` with no scripts
 * (`sandbox=""`, `srcDoc`), scaled to the width of its box. Nothing in the frame can be
 * pressed or focused; the box and the parts around it can. The document opens with the style
 * frames' Content-Security-Policy (`styleFrameDoc`): no script and no request, whatever the
 * style holds.
 */

"use client"

import { useEffect, useRef, useState } from "react"
import { SandboxFrame } from "./SandboxFrame"
import { styleFrameDoc } from "./styleFrame"

export const STYLE_SLIDE = { width: 1920, height: 1080 } as const

interface ScaledFrameProps {
  srcDoc: string
  title: string
}

export function ScaledFrame({ srcDoc, title }: ScaledFrameProps) {
  const box = useRef<HTMLDivElement>(null)
  const [width, setWidth] = useState(0)
  useEffect(() => {
    const el = box.current
    if (!el) return
    setWidth(el.getBoundingClientRect().width)
    if (typeof ResizeObserver === "undefined") return
    const observer = new ResizeObserver(([entry]) => setWidth(entry.contentRect.width))
    observer.observe(el)
    return () => observer.disconnect()
  }, [])
  return (
    <div ref={box} className="relative aspect-video w-full overflow-hidden">
      {/* Drawn before the first measurement too (scale 0, unseen), so it starts loading at once. */}
      <div
        className="pointer-events-none absolute left-0 top-0 origin-top-left"
        style={{ width: STYLE_SLIDE.width, height: STYLE_SLIDE.height, transform: `scale(${width / STYLE_SLIDE.width})` }}
      >
        <SandboxFrame sandbox="" srcDoc={styleFrameDoc(srcDoc)} title={title} tabIndex={-1} className="pointer-events-none h-full w-full border-0" />
      </div>
    </div>
  )
}
