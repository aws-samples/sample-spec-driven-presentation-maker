// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * Operations — the deck's own operations in the header: open the folder and the file that was
 * made, present, print to a PDF, download. Each is a button the outer part passed
 * (`ports.operations`); one it did not pass is not drawn. Two downloads (the PPTX with and
 * without its notes) are a menu.
 *
 * Each button is an icon and a word; under 1024 px of the surface the word is hidden and the
 * button keeps its name. A failure is the surface's notice, with "Retry".
 */

"use client"

import { Download, ExternalLink, FileText, FolderOpen, Presentation, Printer, type LucideIcon } from "lucide-react"
import { useTranslations } from "next-intl"
import type { DeckOperations, DeckSnapshot, Operation } from "@/deck-surface/ports"
import { Menu } from "@/deck-surface/ui/Menu"
import { useNotice } from "@/deck-surface/ui/Notice"

const BUTTON = "inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 text-xs text-foreground-muted transition-colors hover:bg-background-hover hover:text-foreground disabled:cursor-default disabled:opacity-40"
const WORD = "@max-5xl/surface:sr-only"

interface OperationsProps {
  operations: DeckOperations | undefined
  format: DeckSnapshot["format"]
}

type Key = "openFolder" | "openFile" | "present" | "printPdf" | "pptx" | "pptx-without-notes" | "html"

export function Operations({ operations, format }: OperationsProps) {
  const t = useTranslations("deckSurface.operations")
  const notify = useNotice()
  if (!operations) return null

  const ERROR: Record<Key, string> = {
    openFolder: "errorOpenFolder",
    openFile: format === "html" ? "errorOpenHtml" : "errorOpenPptx",
    present: "errorPresent",
    printPdf: "errorPdf",
    pptx: "errorDownloadPptx",
    "pptx-without-notes": "errorDownloadPptx",
    html: "errorDownloadHtml",
  }
  const run = (key: Key, operation: Operation) => {
    const attempt = () => {
      operation.run().catch((err: unknown) => {
        console.error(t(ERROR[key]), err)
        notify({ kind: "error", text: t(ERROR[key]), action: { label: t("retry"), run: attempt } })
      })
    }
    attempt()
  }
  const button = (key: Key, operation: Operation | undefined, Icon: LucideIcon, label: string, word: string) => operation && (
    <button key={key} type="button" className={BUTTON} disabled={!operation.enabled} aria-label={label} title={label} onClick={() => run(key, operation)}>
      <Icon className="h-3.5 w-3.5" />
      <span className={WORD}>{word}</span>
    </button>
  )

  const downloads = operations.downloads ?? []
  const html = format === "html"
  return (
    <>
      {button("openFolder", operations.openFolder, FolderOpen, t("openFolder"), t("folder"))}
      {button("openFile", operations.openFile, html ? ExternalLink : FileText, t(html ? "openHtml" : "openPptx"), t(html ? "open" : "pptx"))}
      {button("present", operations.present, Presentation, t("presentAria"), t("present"))}
      {button("printPdf", operations.printPdf, Printer, t("pdfAria"), t("pdf"))}
      {downloads.length > 1 ? (
        <Menu
          label={t("downloadPptx")}
          title={t("downloadPptx")}
          className={BUTTON}
          items={downloads.map((download) => ({
            id: download.id,
            label: t(download.id === "pptx" ? "pptxWithNotes" : download.id === "pptx-without-notes" ? "pptxWithoutNotes" : "downloadHtml"),
            enabled: download.enabled,
            run: () => run(download.id, download),
          }))}
        >
          <Download className="h-3.5 w-3.5" />
          <span className={WORD}>{t("pptx")}</span>
        </Menu>
      ) : downloads.map((download) => button(
        download.id, download, Download,
        t(download.id === "html" ? "downloadHtml" : "downloadPptx"), t(download.id === "html" ? "html" : "pptx"),
      ))}
    </>
  )
}
