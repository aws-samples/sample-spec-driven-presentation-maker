// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * Spec waiting animations — shown while the agent is drafting each spec file (the brief's and
 * the art direction's are the deck surface's: brief/BriefWaiting.tsx, art/ArtWaiting.tsx).
 *
 * OutlineWaiting: tree growing with trunk, branches, and colorful nodes.
 *
 * Colors use the five agent identity tokens (--agent-layout through --agent-decorator).
 * All animations respect prefers-reduced-motion.
 */

"use client"

import { useTranslations } from "next-intl"

/**
 * The five agent identity colors used for waiting animations.
 * Uses CSS custom properties for theme-awareness.
 */
export const AGENT_WAIT_COLORS = [
  { css: "var(--agent-layout)" },
  { css: "var(--agent-content)" },
  { css: "var(--agent-visual)" },
  { css: "var(--agent-data)" },
  { css: "var(--agent-decorator)" },
]

/** Outline: tree growing with trunk, branches, and colorful nodes. */
export function OutlineWaiting() {
  const t = useTranslations("specWaiting")
  const nodes = [
    { level: 0, color: 0 }, { level: 1, color: 2 }, { level: 1, color: 3 },
    { level: 0, color: 1 }, { level: 1, color: 4 }, { level: 1, color: 2 },
    { level: 0, color: 3 },
  ]
  return (
    <div className="outline-waiting flex flex-col items-center gap-6">
      <div className="relative w-56" style={{ height: 220 }}>
        {/* Trunk line */}
        <div
          className="absolute left-[14px] top-0 w-[2px] rounded-full"
          style={{
            background: `linear-gradient(to bottom, ${AGENT_WAIT_COLORS[0].css}, ${AGENT_WAIT_COLORS[1].css})`,
            animation: "outline-trunk-grow 1.2s ease-out both",
            height: "100%",
          }}
        />
        {/* Nodes */}
        {nodes.map((n, i) => {
          const c = AGENT_WAIT_COLORS[n.color]
          const y = i * 30
          const isParent = n.level === 0
          const size = isParent ? 12 : 9
          const left = isParent ? 9 : 28
          return (
            <div key={i} className="absolute flex items-center" style={{ top: y, left }}>
              {/* Branch line for children */}
              {!isParent && (
                <div
                  className="absolute h-[1.5px] rounded-full"
                  style={{
                    left: -14,
                    width: 16,
                    background: c.css,
                    opacity: 0.4,
                    animation: `outline-wait-branch 0.4s ease-out ${0.8 + i * 0.15}s both`,
                  }}
                />
              )}
              {/* Node dot */}
              <div
                className="outline-wait-node-el rounded-full"
                style={{
                  width: size,
                  height: size,
                  background: c.css,
                  "--node-color": c.css,
                  animation: `outline-wait-node 0.5s cubic-bezier(0.22, 1, 0.36, 1) ${0.6 + i * 0.15}s both`,
                } as React.CSSProperties}
              />
              <div
                className="outline-wait-glow-el absolute rounded-full"
                style={{
                  width: size,
                  height: size,
                  "--node-color": c.css,
                  animation: `outline-wait-glow 2.5s ease-in-out ${i * 0.3}s infinite`,
                } as React.CSSProperties}
              />
              {/* Label line */}
              <div
                className="ml-3 h-[4px] rounded-full"
                style={{
                  width: isParent ? 80 : 56,
                  background: c.css,
                  opacity: 0.2,
                  animation: `brief-line 3.6s ease-in-out ${0.8 + i * 0.2}s infinite`,
                }}
              />
            </div>
          )
        })}
      </div>
      <p className="text-sm text-foreground-muted">{t("structuringOutline")}</p>
    </div>
  )
}
