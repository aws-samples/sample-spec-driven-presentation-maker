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

export function AssetDropTarget({ onFiles, disabled, children }: {
  onFiles: (raws: RawFile[]) => void
  disabled?: boolean
  children: ReactNode
}) {
  const t = useTranslations("assetsPage")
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
        <div className="pointer-events-none fixed inset-0 z-40 flex items-center justify-center bg-brand-teal/[0.06] p-6">
          <div className="flex h-full w-full flex-col items-center justify-center gap-3 rounded-2xl border-2 border-dashed border-brand-teal/50">
            <Upload className="h-8 w-8 text-brand-teal/70" />
            <span className="text-sm font-medium text-brand-teal">{t("dropOverlay")}</span>
          </div>
        </div>
      )}
    </div>
  )
}
