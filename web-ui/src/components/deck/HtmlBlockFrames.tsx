// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * HtmlBlockFrames — the HTML blocks of a PPTX slide, running over the slide's live preview.
 *
 * The compose payload carries each block's box as fractions of the slide; the deck API
 * gives each block's document (the one the build put into the PPTX) as a URL in the same
 * order. Each runs in its own sandboxed iframe over its box, above the poster the SVG draws
 * there. The caller mounts this only while the slide is on screen and not being drawn, so
 * a block that leaves the screen stops, and starts again from its first state on return.
 *
 * A block runs its own scripts: `sandbox="allow-scripts"` only, never `allow-same-origin`
 * (the document would share the app's origin and storage). Cloud URLs are S3 presigned URLs
 * on a different origin from the app; local URLs are served with a CSP `sandbox` header.
 *
 * The frame's ground is white: PowerPoint shows a block's transparent background as white,
 * and the poster under the frame must not show through it.
 */

"use client"

import { useEffect, useState } from "react"
import { useTranslations } from "next-intl"
import { previewIdentity } from "@/lib/preview"

/** The iframe sandbox tokens of an HTML block (exported for tests). */
export const HTML_BLOCK_SANDBOX = "allow-scripts"

/** A block's box as fractions of the slide (compose payload `blocks`). */
export interface HtmlBlockBox {
  x: number
  y: number
  width: number
  height: number
}

function isFraction(value: unknown): value is number {
  return typeof value === "number" && Number.isFinite(value) && value >= 0 && value <= 1
}

/** The `blocks` of a compose payload; an absent or malformed list is no blocks. */
export function parseBlockBoxes(value: unknown): HtmlBlockBox[] {
  if (!Array.isArray(value)) return []
  const boxes: HtmlBlockBox[] = []
  for (const item of value) {
    const box = item as Partial<HtmlBlockBox> | null
    if (!box || typeof box !== "object") return []
    if (![box.x, box.y, box.width, box.height].every(isFraction)) return []
    boxes.push({ x: box.x!, y: box.y!, width: box.width!, height: box.height! })
  }
  return boxes
}

/** One block. A re-signed URL for the same document keeps the running block. */
function BlockFrame({ url, box, title }: { url: string; box: HtmlBlockBox; title: string }) {
  const [src, setSrc] = useState(url)
  useEffect(() => {
    setSrc((current) => (previewIdentity(current) === previewIdentity(url) ? current : url))
  }, [url])
  return (
    <iframe
      src={src}
      title={title}
      sandbox={HTML_BLOCK_SANDBOX}
      referrerPolicy="no-referrer"
      data-html-block=""
      className="pointer-events-auto absolute border-0 bg-white"
      style={{
        left: `${box.x * 100}%`,
        top: `${box.y * 100}%`,
        width: `${box.width * 100}%`,
        height: `${box.height * 100}%`,
      }}
    />
  )
}

interface HtmlBlockFramesProps {
  boxes: HtmlBlockBox[]
  urls: (string | null)[]
}

export function HtmlBlockFrames({ boxes, urls }: HtmlBlockFramesProps) {
  const t = useTranslations("carousel")
  // Box i and document i are one block only when both lists come from the same build.
  if (urls.length !== boxes.length) return null
  return (
    <>
      {boxes.map((box, i) => {
        const url = urls[i]
        // A block without its document keeps the poster the SVG draws.
        if (!url) return null
        return <BlockFrame key={i} url={url} box={box} title={t("htmlBlockTitle", { number: i + 1 })} />
      })}
    </>
  )
}
