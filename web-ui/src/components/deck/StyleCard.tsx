// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * StyleCard — Individual style card with iframe cover preview.
 *
 * Used in the art-direction style gallery. Renders the style's cover HTML
 * in a scaled sandboxed iframe.
 */

"use client"

import { useEffect, useMemo, useRef, useState } from "react"
import type { StyleEntry } from "@/services/deckService"
import { buildCoverDoc } from "@/components/StyleSlidePreview"
import { useTranslations } from "next-intl"

export function StyleCard({ style, index, onClick }: { style: StyleEntry; index: number; onClick: (name: string) => void }) {
  const t = useTranslations("stylePicker")
  const iframeWidth = 1920
  const iframeHeight = 1080
  const cardRef = useRef<HTMLDivElement>(null)
  const [scale, setScale] = useState(0.2)

  useEffect(() => {
    const el = cardRef.current
    if (!el) return
    const ro = new ResizeObserver(([entry]) => {
      setScale(entry.contentRect.width / iframeWidth)
    })
    ro.observe(el)
    return () => ro.disconnect()
  }, [])

  const coverDoc = useMemo(() => style.html ? buildCoverDoc(style.html) : "", [style.html])

  return (
    <div
      ref={cardRef}
      role="button"
      tabIndex={0}
      onClick={() => onClick(style.name)}
      onKeyDown={e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); onClick(style.name) } }}
      className="group text-left rounded-xl border border-border overflow-hidden transition-all duration-300 hover:border-border-hover hover:-translate-y-[2px] hover:shadow-[var(--shadow-lift)] motion-reduce:hover:translate-y-0 focus:outline-none focus:ring-2 focus:ring-ring animate-[card-in_0.5s_ease_both] cursor-pointer"
      style={{ animationDelay: `${index * 60}ms` }}
      aria-label={t("previewStyleAria", { name: style.name })}
    >
      <div className="relative overflow-hidden bg-black/20" style={{ height: iframeHeight * scale }}>
        {coverDoc ? (
          <iframe
            srcDoc={coverDoc}
            sandbox=""
            title={style.name}
            style={{
              width: iframeWidth,
              height: iframeHeight,
              transform: `scale(${scale})`,
              transformOrigin: "top left",
              border: "none",
              pointerEvents: "none",
            }}
            tabIndex={-1}
          />
        ) : (
          <div className="absolute inset-0 flex items-center justify-center text-foreground-muted text-xs">
            No preview
          </div>
        )}
        <div className="absolute inset-0 bg-brand-teal/0 group-hover:bg-brand-teal/5 transition-colors duration-300" />
      </div>
      <div className="px-3 py-2.5 border-t border-border">
        <div className="flex items-center gap-1.5">
          <p className="text-sm font-medium text-foreground group-hover:text-brand-teal transition-colors truncate">{style.name}</p>
          {style.source === "user" && (
            <span className="flex-none text-[11px] px-1.5 py-0.5 rounded-full bg-brand-teal/10 text-brand-teal font-medium">{t("custom")}</span>
          )}
        </div>
        {style.description && (
          <p className="text-xs text-foreground-muted mt-0.5 line-clamp-1">{style.description}</p>
        )}
      </div>
    </div>
  )
}
