// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * SlidesWaiting — the Slides tab before a slide can be shown: "No slides yet", or, while the
 * agent works, cards fanning out in the five agents' colours (keyframes in surface.css, still
 * under reduced motion).
 */

"use client"

import { Layers } from "lucide-react"
import { useTranslations } from "next-intl"

const AGENTS = ["var(--agent-layout)", "var(--agent-content)", "var(--agent-visual)", "var(--agent-data)"]

export function SlidesWaiting({ busy }: { busy: boolean }) {
  const t = useTranslations("deckSurface.states")
  return (
    <div className="flex flex-1 flex-col items-center justify-center px-6 py-20 text-center">
      {busy ? (
        <div className="compose-waiting flex flex-col items-center gap-6" role="status">
          <div className="relative h-[100px] w-40" aria-hidden="true">
            {AGENTS.map((colour, i) => (
              // The card is turned where it stands; inside it, it rises and falls.
              <div key={i} className="absolute left-1/2" style={{ bottom: i * 5, transform: `translateX(-50%) rotate(${(i - 1.5) * 8}deg)` }}>
                <div
                  className="compose-card h-[50px] w-20 overflow-hidden rounded-lg bg-background-raised"
                  style={{
                    border: `1.5px solid ${colour}`,
                    boxShadow: `0 0 12px color-mix(in oklab, ${colour} 19%, transparent)`,
                    animation: `compose-fan 2.4s ease-in-out ${i * 0.15}s infinite`,
                  }}
                >
                  <div className="flex flex-col gap-1 p-1.5">
                    {[0, 1, 2].map((j) => (
                      <div
                        key={j}
                        className="h-[2.5px] rounded-full"
                        style={{ width: `${70 - j * 15}%`, background: colour, opacity: 0.3, animation: `compose-inner-line 2.4s ease-in-out ${i * 0.15 + j * 0.2}s infinite` }}
                      />
                    ))}
                  </div>
                </div>
              </div>
            ))}
          </div>
          <p className="text-sm text-foreground-muted">{t("makingSlides")}</p>
        </div>
      ) : (
        <>
          <div className="mb-4 flex h-14 w-14 items-center justify-center rounded-2xl bg-muted text-foreground-muted" aria-hidden="true">
            <Layers className="h-7 w-7" />
          </div>
          <p className="text-sm text-foreground-muted">{t("noSlides")}</p>
        </>
      )}
    </div>
  )
}
