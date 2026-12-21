// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * BlockFrames — the HTML blocks of a slide, running over its SVG on the stage.
 *
 * Each block is a document of its own in a `SandboxFrame` with `sandbox="allow-scripts"`, over
 * the box the slide gives it (fractions of the slide), above the poster the SVG draws there.
 * The surface never talks to a block. The stage mounts this only while it is shown and not
 * drawing, so a block that goes away stops and starts from its first state when it returns.
 *
 * The frame's ground is white: PowerPoint shows a block's transparent background as white, and
 * the poster under the frame must not show through it.
 */

"use client"

import { useTranslations } from "next-intl"
import type { SlideBlock } from "@/deck-surface/ports"
import { SandboxFrame } from "@/deck-surface/ui/SandboxFrame"

/** `slug`: the slide the blocks are on; each block is named `<slug>/<n>` (`data-name`, design §10.3). */
export function BlockFrames({ slug, blocks }: { slug: string; blocks: readonly SlideBlock[] }) {
  const t = useTranslations("deckSurface.slides")
  return (
    <div className="pointer-events-none absolute inset-0 overflow-hidden">
      {blocks.map((block, i) => {
        const title = t("htmlBlockTitle", { number: i + 1 })
        const source = "src" in block ? { src: block.src } : { srcDoc: block.srcDoc }
        return (
          <div
            key={i}
            data-html-block=""
            data-surface="frame"
            data-name={`${slug}/${i + 1}`}
            className="pointer-events-auto absolute bg-white"
            style={{ left: `${block.x * 100}%`, top: `${block.y * 100}%`, width: `${block.width * 100}%`, height: `${block.height * 100}%` }}
          >
            <SandboxFrame {...source} sandbox="allow-scripts" referrerPolicy="no-referrer" title={title} className="h-full w-full border-0" />
          </div>
        )
      })}
    </div>
  )
}
