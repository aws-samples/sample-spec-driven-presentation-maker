// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * FrameSlide — the still preview of one slide of an HTML deck: its document at the deck's size
 * in a `SandboxFrame` with no scripts (`sandbox=""`), scaled down to the box it is in. Nothing
 * in it can be pressed or focused.
 */

"use client"

import { useEffect, useRef, useState } from "react"
import { SandboxFrame } from "@/deck-surface/ui/SandboxFrame"

interface FrameSlideProps {
  src: string
  title: string
  size: { width: number; height: number }
}

export function FrameSlide({ src, title, size }: FrameSlideProps) {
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
  const scale = width / size.width
  return (
    <div ref={box} className="pointer-events-none absolute inset-0 overflow-hidden">
      {/* Drawn before the first measurement too (scale 0, unseen), so it starts loading at once. */}
      <div className="absolute left-0 top-0 origin-top-left" style={{ width: size.width, height: size.height, transform: `scale(${scale})` }}>
        <SandboxFrame src={src} sandbox="" referrerPolicy="no-referrer" title={title} tabIndex={-1} className="h-full w-full border-0" />
      </div>
    </div>
  )
}
