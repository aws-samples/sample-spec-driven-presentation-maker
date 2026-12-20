// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * SandboxFrame — the one part of the surface that draws an `iframe`, posts to it and listens
 * for its messages (eslint.config.mjs lets no other file of the surface do so).
 *
 * What a frame holds comes from outside (a slide of an HTML deck, a style, an HTML block, the
 * deck itself) and is data, not the surface's code. So the sandbox is one of three strings,
 * closed by the type: none of them has `allow-same-origin`, `allow-top-navigation*` or
 * `allow-modals`. `""`: no scripts (a still slide, a style). `"allow-scripts"`: an HTML block,
 * which the surface never talks to. The last: the HTML deck's player, whose links open in a
 * new tab of their own.
 *
 * `post` sends a string to this frame's own window and nowhere else; `onMessage` hears only
 * what that window sent, never the host's window or another frame.
 */

"use client"

import { useEffect, useImperativeHandle, useRef } from "react"
import type { Ref } from "react"

export type Sandbox = "" | "allow-scripts" | "allow-scripts allow-popups allow-popups-to-escape-sandbox"

/** Either a URL or a whole document, never both. */
type Source = { src: string; srcDoc?: never } | { srcDoc: string; src?: never }

export type SandboxFrameProps = Source & {
  sandbox: Sandbox
  title: string
  allow?: "fullscreen *"
  referrerPolicy?: "no-referrer"
  onLoad?(): void
  /** What this frame's window posted; messages from any other window are not passed. */
  onMessage?(data: unknown): void
  className?: string
  tabIndex?: number
  ref?: Ref<SandboxFrameHandle>
}

export interface SandboxFrameHandle {
  /** Posts a string to this frame's window. */
  post(message: string): void
  focus(): void
  requestFullscreen(): void
}

export function SandboxFrame({ sandbox, src, srcDoc, title, allow, referrerPolicy, onLoad, onMessage, className, tabIndex, ref }: SandboxFrameProps) {
  const frameRef = useRef<HTMLIFrameElement>(null)

  useImperativeHandle(ref, () => ({
    post(message: string) {
      // A sandboxed frame without allow-same-origin has an opaque origin, so the target
      // origin cannot be narrower than "*"; the target is this frame's own window.
      frameRef.current?.contentWindow?.postMessage(message, "*") // nosemgrep: wildcard-postmessage-configuration — opaque-origin sandboxed iframe, payload is a string the surface wrote with no data of the app
    },
    focus() { frameRef.current?.focus() },
    requestFullscreen() { void frameRef.current?.requestFullscreen?.() },
  }), [])

  const onMessageRef = useRef(onMessage)
  useEffect(() => { onMessageRef.current = onMessage })
  const listening = !!onMessage
  useEffect(() => {
    if (!listening) return
    const hear = (event: MessageEvent) => {
      const own = frameRef.current?.contentWindow
      if (!own || event.source !== own) return
      onMessageRef.current?.(event.data)
    }
    window.addEventListener("message", hear)
    return () => window.removeEventListener("message", hear)
  }, [listening])

  return (
    <iframe
      ref={frameRef}
      src={src}
      srcDoc={srcDoc}
      title={title}
      sandbox={sandbox}
      allow={allow}
      referrerPolicy={referrerPolicy}
      onLoad={onLoad ? () => onLoad() : undefined}
      className={className}
      tabIndex={tabIndex}
    />
  )
}
