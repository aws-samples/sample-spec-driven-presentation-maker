// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * OutlineWaiting — the Outline tab before there is an outline: "No outline yet", or, while the
 * agent works, a tree growing (a trunk, branches, nodes in the five agents' colours; keyframes
 * in surface.css, still under reduced motion).
 */

"use client"

import type { CSSProperties } from "react"
import { useTranslations } from "next-intl"

const AGENTS = ["var(--agent-layout)", "var(--agent-content)", "var(--agent-visual)", "var(--agent-data)", "var(--agent-decorator)"]
const NODES = [
  { level: 0, color: 0 }, { level: 1, color: 2 }, { level: 1, color: 3 },
  { level: 0, color: 1 }, { level: 1, color: 4 }, { level: 1, color: 2 },
  { level: 0, color: 3 },
]

export function OutlineWaiting({ busy }: { busy: boolean }) {
  const t = useTranslations("deckSurface.states")
  return (
    <div className="flex flex-1 flex-col items-center justify-center px-6 py-20 text-center">
      {busy ? <Tree label={t("makingOutline")} /> : <p className="text-sm text-foreground-muted">{t("noOutline")}</p>}
    </div>
  )
}

function Tree({ label }: { label: string }) {
  return (
    <div className="outline-waiting flex flex-col items-center gap-6" role="status">
      <div className="relative h-[220px] w-56" aria-hidden="true">
        <div
          className="absolute left-[14px] top-0 h-full w-[2px] rounded-full"
          style={{ background: `linear-gradient(to bottom, ${AGENTS[0]}, ${AGENTS[1]})`, animation: "outline-trunk-grow 1.2s ease-out both" }}
        />
        {NODES.map((node, i) => {
          const colour = AGENTS[node.color]
          const parent = node.level === 0
          const size = parent ? 12 : 9
          return (
            <div key={i} className="absolute flex items-center" style={{ top: i * 30, left: parent ? 9 : 28 }}>
              {!parent && (
                <div
                  className="absolute h-[1.5px] rounded-full"
                  style={{ left: -14, width: 16, background: colour, opacity: 0.4, animation: `outline-wait-branch 0.4s ease-out ${0.8 + i * 0.15}s both` }}
                />
              )}
              <div
                className="outline-wait-node-el rounded-full"
                style={{ width: size, height: size, background: colour, animation: `outline-wait-node 0.5s cubic-bezier(0.22, 1, 0.36, 1) ${0.6 + i * 0.15}s both` }}
              />
              {/* The glow is drawn in the node's colour (currentColor in the keyframes). */}
              <div
                className="outline-wait-glow-el absolute rounded-full"
                style={{ width: size, height: size, color: colour, animation: `outline-wait-glow 2.5s ease-in-out ${i * 0.3}s infinite` } as CSSProperties}
              />
              <div
                className="ml-3 h-[4px] rounded-full"
                style={{ width: parent ? 80 : 56, background: colour, opacity: 0.2, animation: `brief-line 3.6s ease-in-out ${0.8 + i * 0.2}s infinite` }}
              />
            </div>
          )
        })}
      </div>
      <p className="text-sm text-foreground-muted">{label}</p>
    </div>
  )
}
