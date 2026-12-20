// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * ReadState — where the panels go before the deck can be shown (design §6.11): while it is
 * read, a spinner and "Loading the deck…"; when it could not be read, the reason and Reload
 * (when the outer part can read again). The box keeps its height in `content` too.
 */

"use client"

import { Loader2 } from "lucide-react"
import { useTranslations } from "next-intl"
import type { DeckRead } from "@/deck-surface/ports"

type NotReady = Extract<DeckRead, { status: "loading" } | { status: "failed" }>

const BOX = "flex min-h-64 flex-1 flex-col items-center justify-center gap-3 px-6 py-16 text-center"

export function ReadState({ read }: { read: NotReady }) {
  const t = useTranslations("deckSurface.states")
  if (read.status === "loading") {
    return (
      <div role="status" data-surface="read-state" data-state="loading" className={BOX}>
        <Loader2 className="h-5 w-5 text-foreground-muted motion-safe:animate-spin" aria-hidden="true" />
        <p className="text-sm text-foreground-muted">{t("loading")}</p>
      </div>
    )
  }
  return (
    <div role="alert" data-surface="read-state" data-state="failed" className={BOX}>
      <p className="text-sm font-medium text-foreground">{t("loadFailed")}</p>
      {read.message && <p className="max-w-[36rem] text-xs text-foreground-muted wrap-break-word">{read.message}</p>}
      {read.retry && <ReloadButton onClick={read.retry} />}
    </div>
  )
}

export function ReloadButton({ onClick }: { onClick(): void }) {
  const t = useTranslations("deckSurface.states")
  return (
    <button
      type="button"
      onClick={onClick}
      className="mt-1 rounded-md border border-border px-3 py-1.5 text-sm text-foreground hover:bg-background-hover focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
    >
      {t("reload")}
    </button>
  )
}
