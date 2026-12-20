// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * ScriptWarning — the header's mark on an HTML deck whose slide scripts can send data outside
 * the deck (navigation, new tabs, external URLs, WebRTC). Those scripts run in the Present tab
 * and in the downloaded file; the mark's name says which slides and what kinds.
 */

"use client"

import { AlertTriangle } from "lucide-react"
import { useLocale, useTranslations } from "next-intl"
import type { ScriptWarning as Warning } from "@/deck-surface/ports"

type Kind = Warning["kinds"][number]

const KIND_KEYS: Record<Kind, "navigation" | "popup" | "externalUrl" | "webrtc"> = {
  navigation: "navigation",
  popup: "popup",
  "external-url": "externalUrl",
  webrtc: "webrtc",
}

export function ScriptWarning({ warnings }: { warnings: Warning[] }) {
  const t = useTranslations("deckSurface.header")
  const locale = useLocale()
  const list = new Intl.ListFormat(locale, { style: "long", type: "conjunction" })
  const slugs = list.format(warnings.map((w) => w.slug))
  const kinds = list.format(
    (Object.keys(KIND_KEYS) as Kind[])
      .filter((kind) => warnings.some((w) => w.kinds.includes(kind)))
      .map((kind) => t(`scriptKind.${KIND_KEYS[kind]}`)),
  )
  const detail = t("scriptWarningDetail", { slugs, kinds })
  return (
    <span role="img" className="inline-flex flex-none items-center gap-1.5 text-xs text-warning-text" title={detail} aria-label={detail}>
      <AlertTriangle className="h-3.5 w-3.5" />
      <span aria-hidden="true" className="whitespace-nowrap @max-[800px]/surface:hidden">{t("scriptWarning")}</span>
    </span>
  )
}
