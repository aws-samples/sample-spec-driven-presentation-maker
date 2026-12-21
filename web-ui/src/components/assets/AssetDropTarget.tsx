// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
"use client"

/**
 * Page-wide drop target for files, folders and ZIPs, and ⌘V / Ctrl+V of clipboard images
 * (design §8.3 "入口"). It only gathers raw files; `collectFiles` sorts them.
 */

import { useEffect, useRef, useState, type DragEvent, type ReactNode } from "react"
import { useTranslations } from "next-intl"
import { Upload } from "lucide-react"
import { rawFilesFromDataTransfer, type RawFile } from "@/lib/assets/collectFiles"

function carriesFiles(dt: DataTransfer | null): boolean {
  return !!dt && Array.from(dt.types ?? []).includes("Files")
}

export function AssetDropTarget({ onFiles, disabled, destination, children }: {
  onFiles: (raws: RawFile[]) => void
  disabled?: boolean
  /** Where a drop is saved unless changed in the dialog. */
  destination: string
  children: ReactNode
}) {
  const t = useTranslations("assetAdd.pageDrop")
  const [over, setOver] = useState(false)
  const depth = useRef(0)
  const latest = useRef({ onFiles, disabled })
  useEffect(() => { latest.current = { onFiles, disabled } })

  useEffect(() => {
    const onPaste = (event: ClipboardEvent) => {
      const dt = event.clipboardData
      if (latest.current.disabled || !dt) return
      const hasFile = Array.from(dt.items ?? []).some((item) => item.kind === "file") || (dt.files?.length ?? 0) > 0
      if (!hasFile) return
      event.preventDefault()
      // The clipboard's items are read before the handler returns.
      rawFilesFromDataTransfer(dt).then((raws) => { if (raws.length) latest.current.onFiles(raws) })
    }
    document.addEventListener("paste", onPaste)
    return () => document.removeEventListener("paste", onPaste)
  }, [])

  const onDragEnter = (e: DragEvent) => {
    if (!carriesFiles(e.dataTransfer)) return
    depth.current += 1
    setOver(true)
  }
  const onDragOver = (e: DragEvent) => {
    if (!carriesFiles(e.dataTransfer)) return
    e.preventDefault()
    e.dataTransfer.dropEffect = disabled ? "none" : "copy"
  }
  const onDragLeave = () => {
    depth.current = Math.max(0, depth.current - 1)
    if (depth.current === 0) setOver(false)
  }
  const onDrop = (e: DragEvent) => {
    if (!carriesFiles(e.dataTransfer)) return
    e.preventDefault()
    depth.current = 0
    setOver(false)
    if (disabled) return
    // The entries are taken synchronously inside the handler; the walk continues afterwards.
    rawFilesFromDataTransfer(e.dataTransfer).then((raws) => { if (raws.length) onFiles(raws) })
  }

  return (
    <div className="relative flex min-h-0 flex-1 flex-col" onDragEnter={onDragEnter} onDragOver={onDragOver} onDragLeave={onDragLeave} onDrop={onDrop}>
      {children}
      {over && !disabled && (
        <div className="pointer-events-none fixed inset-0 z-40 flex flex-col items-center justify-center gap-2 bg-background/90 text-foreground-secondary animate-in fade-in duration-100 before:absolute before:inset-3 before:rounded-2xl before:border-[1.5px] before:border-foreground-muted">
          <Upload className="mb-1 h-7 w-7 text-foreground-muted" strokeWidth={1.6} />
          <span className="text-[15px] font-medium text-foreground">{t("title")}</span>
          <span className="text-xs text-foreground-muted">{t("hint", { source: destination })}</span>
        </div>
      )}
    </div>
  )
}
