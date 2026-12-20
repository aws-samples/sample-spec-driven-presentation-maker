// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * SvgSlide — a slide's compose payload drawn as SVG in the surface's own document.
 *
 * Every fragment (the background, the defs the slide uses, each part) goes through `safeSvg`
 * first, and its nodes are placed; nothing is written as markup. With `draw`, the changed
 * parts are drawn by the agents (`agentAnimation`) unless the reader asked for reduced motion;
 * otherwise the slide is drawn in its final state. `onDrawing` tells when a drawing starts and
 * ends; `onBlanked` how many images could not be shown.
 */

"use client"

import { useEffect, useRef, useState } from "react"
import { useTranslations } from "next-intl"
import type { SlideContent } from "@/deck-surface/ports"
import { startAgentAnimation } from "./agentAnimation"
import { usedDefs } from "./defs"
import { partKey } from "./partKey"
import { safeSvg } from "./safeSvg"

const SVG_NS = "http://www.w3.org/2000/svg"
const STAGGER_MS = 260

export type SvgContent = Extract<SlideContent, { kind: "svg" }>

interface SvgSlideProps {
  content: SvgContent
  /** Draw the changed parts (the stage, for a slide not drawn there with this stamp). */
  draw?: boolean
  reducedMotion?: boolean
  onDrawing?(drawing: boolean): void
  onBlanked?(count: number): void
  className?: string
}

export function SvgSlide({ content, draw = false, reducedMotion = false, onDrawing, onBlanked, className }: SvgSlideProps) {
  const t = useTranslations("deckSurface.slides")
  const box = useRef<HTMLDivElement>(null)
  const [unreadable, setUnreadable] = useState<SvgContent | null>(null)
  const callbacks = useRef({ onDrawing, onBlanked })
  useEffect(() => { callbacks.current = { onDrawing, onBlanked } })

  useEffect(() => {
    const container = box.current
    if (!container) return
    const fragments = content.parts.map((part) => part.svg)
    const defs = usedDefs(content.defs, [content.bgSvg ?? "", ...fragments])
    const safe = safeSvg([content.bgSvg ?? "", defs, ...fragments])
    if (!safe) {
      container.replaceChildren()
      setUnreadable(content)
      return
    }
    setUnreadable(null)
    const [bg, defsNodes, ...partNodes] = safe.nodes
    const vb = content.viewBox.split(/\s+/).map(Number)
    const svg = document.createElementNS(SVG_NS, "svg")
    svg.setAttribute("viewBox", content.viewBox)
    svg.setAttribute("preserveAspectRatio", "xMidYMid")
    svg.style.width = "100%"
    svg.style.height = "100%"
    svg.style.display = "block"
    if (content.bgSvg) {
      const g = document.createElementNS(SVG_NS, "g")
      g.append(...bg)
      svg.appendChild(g)
    } else {
      const rect = document.createElementNS(SVG_NS, "rect")
      rect.setAttribute("width", String(vb[2] || 0))
      rect.setAttribute("height", String(vb[3] || 0))
      rect.setAttribute("fill", content.bgFill)
      svg.appendChild(rect)
    }
    svg.append(...defsNodes)
    const animate = draw && !reducedMotion
    const parts = content.parts.map((part, index) => ({ part, index, key: partKey(part.svg) }))
    const targets = new Set(animate ? parts.filter(({ part }) => part.changed && part.bbox).map(({ key }) => key) : [])
    parts.forEach(({ index, key }) => {
      const g = document.createElementNS(SVG_NS, "g")
      g.dataset.index = String(index)
      g.dataset.partKey = key
      g.append(...partNodes[index])
      if (targets.has(key)) g.style.opacity = "0"
      svg.appendChild(g)
    })
    container.replaceChildren(svg)
    callbacks.current.onBlanked?.(safe.blankedImages)
    if (targets.size === 0) return

    let running = true
    callbacks.current.onDrawing?.(true)
    const session = startAgentAnimation({ container, svgEl: svg, vb, parts }, targets, STAGGER_MS, () => {
      running = false
      callbacks.current.onDrawing?.(false)
    })
    return () => {
      session.cancel()
      if (running) callbacks.current.onDrawing?.(false)
    }
  }, [content, draw, reducedMotion])

  return (
    <div className={`relative h-full w-full ${className ?? ""}`}>
      <div ref={box} className="absolute inset-0 overflow-hidden" />
      {unreadable === content && (
        <div className="absolute inset-0 flex items-center justify-center p-4 text-center text-sm text-foreground-muted">{t("loadFailed")}</div>
      )}
    </div>
  )
}
