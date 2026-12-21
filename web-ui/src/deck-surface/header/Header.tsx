// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * Header — the surface's top row (design §6.11), left to right: the deck's title (14 px / 600;
 * the title, else the last part of its location, else its id), the HTML badge, the external
 * access mark, the owner, the location (from 721 px of the surface); the four tabs; the deck's
 * operations (once it is read); the outer part's own controls (`headerSlot`) at the right end.
 *
 * One row from 481 px of the surface; narrower, the title hides and the operations and the
 * outer part's controls wrap below as one block. Under 800 px the row's spacing is cut; where
 * the row still cannot hold everything, the location gives way first, then the tabs' words
 * (the tabs are their icons), then the tabs' check marks and slide count, and only then is
 * the deck's name cut (measured, `useHeaderFit`). Where the row wraps, the marks give way
 * when that keeps the controls beside the tabs. The header is drawn in every state of the
 * reading and when the surface is collapsed, at the same place in the tree, so what the outer
 * part puts in its slot is never rebuilt.
 */

"use client"

import { useRef, type ReactNode } from "react"
import { useLocale, useTranslations } from "next-intl"
import type { DeckOperations, DeckSnapshot } from "@/deck-surface/ports"
import { useHeaderFit } from "./fit"
import { Operations } from "./Operations"
import { ScriptWarning } from "./ScriptWarning"
import { SurfaceTabs } from "./SurfaceTabs"

type TabsProps = Parameters<typeof SurfaceTabs>[0]

interface HeaderProps {
  /** The deck once it is read; null before. */
  snapshot: DeckSnapshot | null
  tabs: TabsProps
  operations: DeckOperations | undefined
  slot?: ReactNode
}

/** The name a deck is shown by: its title, else the last part of where it is, else its id. */
export function deckName(deck: DeckSnapshot): string {
  if (deck.title) return deck.title
  const last = deck.location?.split(/[\\/]/).filter(Boolean).pop()
  return last || deck.deckId
}

export function Header({ snapshot, tabs, operations, slot }: HeaderProps) {
  const t = useTranslations("deckSurface.header")
  const locale = useLocale()
  const name = snapshot ? deckName(snapshot) : null
  const row = useRef<HTMLDivElement>(null)
  const controls = useRef<HTMLDivElement>(null)
  const title = useRef<HTMLDivElement>(null)
  const { written, slides } = tabs
  const marks = `${written.brief}${written.artDirection}${written.outline}${slides.done}/${slides.total}`
  useHeaderFit({ row, controls, title }, `${locale}\n${name ?? ""}\n${snapshot?.location ?? ""}\n${marks}`)
  return (
    <div ref={row} data-surface="header" className="group/header flex flex-none items-center gap-x-3 gap-y-1.5 border-b border-border px-5 py-2 @max-[800px]/surface:gap-x-2 @max-[800px]/surface:px-3 @max-[480px]/surface:flex-wrap @max-[480px]/surface:px-3">
      {snapshot && name !== null && (
        <div ref={title} className="flex min-w-0 shrink items-center gap-2 @max-[480px]/surface:hidden">
          <h2 className="flex-none truncate group-data-[title-fit=cut]/header:min-w-0 group-data-[title-fit=cut]/header:shrink text-sm font-semibold text-foreground" title={name}>{name}</h2>
          {snapshot.format === "html" && (
            <span className="flex-none rounded border border-border px-1.5 py-px text-[11px] font-medium text-foreground-secondary" title={t("htmlTitle")}>
              {t("html")}
            </span>
          )}
          {snapshot.scriptWarnings.length > 0 && <ScriptWarning warnings={snapshot.scriptWarnings} />}
          {snapshot.owner && <span className="flex-none whitespace-nowrap text-xs text-foreground-muted">{t("byOwner", { owner: snapshot.owner })}</span>}
          {snapshot.location && (
            <span className="min-w-0 truncate font-mono text-xs text-foreground-muted @max-[720px]/surface:hidden" title={snapshot.location}>{snapshot.location}</span>
          )}
        </div>
      )}
      <SurfaceTabs {...tabs} />
      <div ref={controls} className="ml-auto flex flex-none items-center gap-1">
        {snapshot && <Operations operations={operations} format={snapshot.format} />}
        {slot}
      </div>
    </div>
  )
}
