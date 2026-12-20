// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * BriefWaiting — while the agent writes the brief: a page being written, its lines in the five
 * agents' colours and a glowing cursor (keyframes in surface.css; still under reduced motion).
 */

"use client"

import { useTranslations } from "next-intl"

const AGENTS = ["var(--agent-layout)", "var(--agent-content)", "var(--agent-visual)", "var(--agent-data)", "var(--agent-decorator)"]
const LINES = [
  { w: 85, color: 0 }, { w: 65, color: 1 }, { w: 90, color: 2 },
  { w: 50, color: 3 }, { w: 75, color: 4 }, { w: 60, color: 0 },
]

export function BriefWaiting() {
  const t = useTranslations("deckSurface.states")
  return (
    <div className="brief-waiting flex flex-col items-center gap-6" role="status">
      <div className="flex w-64 flex-col gap-2.5 rounded-2xl border border-border bg-background-raised p-6" aria-hidden="true">
        {LINES.map((line, i) => (
          <div
            key={i}
            className="brief-line-el h-[5px] rounded-full"
            style={{ width: `${line.w}%`, background: AGENTS[line.color], opacity: 0.5, animation: `brief-line 3s ease-in-out ${i * 0.35}s infinite` }}
          />
        ))}
        <div className="mt-1 flex items-center">
          <div
            className="brief-cursor-glow h-5 w-[3px] rounded-full"
            style={{ background: AGENTS[0], boxShadow: `0 0 12px ${AGENTS[0]}`, animation: "brief-cursor 0.8s step-end infinite", transition: "box-shadow 0.3s ease" }}
          />
        </div>
      </div>
      <p className="text-sm text-foreground-muted">{t("makingBrief")}</p>
    </div>
  )
}
