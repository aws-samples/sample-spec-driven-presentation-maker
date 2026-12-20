// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * The outline's whole text, in a drawer from the right of the panel: every line as it would
 * be saved, with + on a line added since the last save and − on one taken away. The drawer is
 * always drawn and slides with a CSS transition; while it is closed it is `inert`. The panel
 * closes it on Esc.
 */

"use client"

import { useEffect, useRef } from "react"
import { X } from "lucide-react"
import { useTranslations } from "next-intl"
import type { DiffOp } from "./unifiedDiff"

export interface MarkdownDrawerProps {
  open: boolean
  operations: DiffOp[]
  onClose(): void
}

const MARK = { add: "+", del: "−", equal: "" } as const

export function MarkdownDrawer({ open, operations, onClose }: MarkdownDrawerProps) {
  const t = useTranslations("deckSurface.outline")
  const closeRef = useRef<HTMLButtonElement | null>(null)

  useEffect(() => {
    if (open) closeRef.current?.focus({ preventScroll: true })
  }, [open])

  return (
    <div className="outline-drawer-layer" data-open={open || undefined}>
      <button type="button" tabIndex={-1} aria-hidden className="outline-drawer-scrim" onClick={onClose} />
      <aside
        data-surface="outline-drawer"
        aria-label={t("markdownFile")}
        inert={!open}
        className="outline-drawer flex flex-col border-l border-border-hover bg-background-raised"
      >
        <header className="flex flex-none items-center gap-3 border-b border-border px-5 py-3">
          <div className="min-w-0 flex-1">
            <span className="block text-xs text-foreground-muted">{t("markdown")}</span>
            <h2 className="truncate font-mono text-sm font-semibold text-foreground">{t("markdownFile")}</h2>
          </div>
          <button
            ref={closeRef}
            type="button"
            onClick={onClose}
            aria-label={t("closeMarkdown")}
            title={t("closeMarkdown")}
            className="inline-flex h-7 w-7 items-center justify-center rounded-md text-foreground-muted transition-colors hover:bg-background-hover hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
          >
            <X className="h-4 w-4" aria-hidden />
          </button>
        </header>
        <pre data-surface="doc" className="min-h-0 flex-1 overflow-auto px-5 py-4 font-mono text-xs leading-relaxed text-foreground-secondary">
          {operations.map((line, index) => (
            <span
              key={index}
              data-change={line.kind === "equal" ? undefined : line.kind}
              className={`flex ${line.kind === "del" ? "text-foreground-muted line-through" : line.kind === "add" ? "text-foreground" : ""}`}
            >
              <span className={`w-4 flex-none select-none ${line.kind === "add" ? "text-human-text" : "text-foreground-muted"}`}>{MARK[line.kind]}</span>
              <span className="min-w-0 whitespace-pre-wrap break-all">{line.text || " "}</span>
            </span>
          ))}
        </pre>
      </aside>
    </div>
  )
}
