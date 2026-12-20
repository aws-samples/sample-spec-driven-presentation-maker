// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * ArtWaiting — while the agent makes the art direction: the five agents' colours orbiting, and
 * leaning towards the pointer (keyframes in surface.css; still under reduced motion).
 */

"use client"

import { useState, type MouseEvent } from "react"
import { useTranslations } from "next-intl"

const AGENTS = ["var(--agent-layout)", "var(--agent-content)", "var(--agent-visual)", "var(--agent-data)", "var(--agent-decorator)"]
/** How far the dots lean towards the pointer, in px at the box's edge. */
const LEAN_PX = 12

export function ArtWaiting() {
  const t = useTranslations("deckSurface.states")
  const [lean, setLean] = useState({ x: 0, y: 0 })
  const follow = (e: MouseEvent<HTMLDivElement>) => {
    const rect = e.currentTarget.getBoundingClientRect()
    if (rect.width === 0 || rect.height === 0) return
    setLean({ x: ((e.clientX - rect.left) / rect.width - 0.5) * LEAN_PX, y: ((e.clientY - rect.top) / rect.height - 0.5) * LEAN_PX })
  }
  return (
    <div className="art-waiting flex flex-col items-center gap-6" role="status">
      <div
        aria-hidden="true"
        className="relative h-24 w-24"
        style={{ animation: "art-hue 8s linear infinite", transform: `translate(${lean.x}px, ${lean.y}px)`, transition: "transform 0.3s ease-out" }}
        onMouseMove={follow}
        onMouseLeave={() => setLean({ x: 0, y: 0 })}
      >
        {AGENTS.map((colour, i) => (
          <div key={i} className="absolute inset-0 flex items-center justify-center" style={{ animation: `art-orbit 3s ease-in-out ${i * 0.6}s infinite` }}>
            <div className="art-dot h-4 w-4 rounded-full" style={{ background: colour, boxShadow: `0 0 16px ${colour}, 0 0 32px ${colour}` }} />
          </div>
        ))}
        <div className="absolute inset-0 flex items-center justify-center">
          <div
            className="h-3 w-3 rounded-full"
            style={{ background: "oklch(1 0 0 / 25%)", boxShadow: `0 0 12px ${AGENTS[0]}`, animation: "art-center-pulse 2.5s ease-in-out infinite" }}
          />
        </div>
      </div>
      <p className="text-sm text-foreground-muted">{t("makingArtDirection")}</p>
    </div>
  )
}
