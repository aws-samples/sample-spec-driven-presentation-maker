// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * DeckCard — Editorial card with team-derived mesh and unified hover lift.
 *
 * Uses `<div role="button">` instead of `<button>` to allow nested interactive
 * elements (favorite toggle, context menu) without HTML nesting violations.
 *
 * Context menu uses shadcn DropdownMenu (Radix UI) for proper a11y:
 * Escape closes, focus trapping, aria attributes are automatic.
 *
 * @param props.deck - Deck summary data
 * @param props.index - Position in grid for staggered animation delay
 * @param props.isFavorite - Whether this deck is favorited by current user
 * @param props.isOwner - Whether current user owns this deck
 * @param props.onOpen - Callback when card is clicked to open workspace
 * @param props.onToggleFavorite - Callback to toggle favorite status
 * @param props.onDelete - Callback to delete deck (owner only)
 * @param props.onDownload - Callback to download the PPTX with or without speaker notes (two items);
 *   both are disabled while `deck.hasPptx` is false, "with notes" also when `deck.speakerNotes` is
 *   "markdown" (the stored PPTX holds no notes)
 */

"use client"

import { DeckSummary } from "@/services/deckService"
import {
  DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuSeparator, DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu"
import { Layers, Star, MoreHorizontal, Trash2, Building2, Lock, Download, Link, FolderOpen, Check } from "lucide-react"
import { CloudOnly, IS_LOCAL } from "@/lib/mode"
import { formatDate, meshGradient } from "@/lib/utils"
import { useTranslations } from "next-intl"
import { useLocale } from "@/i18n/LocaleProvider"
import { isHtmlPreview } from "@/lib/preview"
import { HtmlSlideFrame } from "@/components/deck/HtmlSlideFrame"
import { deckDisplay } from "@/lib/deckTitle"


interface DeckCardProps {
  deck: DeckSummary
  index: number
  isFavorite?: boolean
  isOwner?: boolean
  onOpen: (deckId: string) => void
  onToggleFavorite?: (deckId: string, action: "add" | "remove") => void
  onDelete?: (deckId: string) => void
  onToggleVisibility?: (deckId: string, visibility: "public" | "private") => void
  /** Download the built PPTX, with or without speaker notes (disabled until the deck has one). */
  onDownload?: (deckId: string, withNotes: boolean) => void
  /** Local: open output.pptx with the default app. */
  onOpenPptx?: (deckId: string) => void
  onOpenFolder?: (deckId: string) => void
  /** Show the hover checkbox and allow this card to join a selection. */
  selectable?: boolean
  /** The list is in selection mode: clicking the card toggles instead of opening. */
  selectionMode?: boolean
  selected?: boolean
  onSelectToggle?: (deckId: string, shiftKey: boolean) => void
}

export function DeckCard({
  deck, index, isFavorite = false, isOwner = true, onOpen, onToggleFavorite, onDelete, onToggleVisibility, onDownload, onOpenPptx, onOpenFolder,
  selectable = false, selectionMode = false, selected = false, onSelectToggle,
}: DeckCardProps) {
  const t = useTranslations("deckCard")
  const { locale } = useLocale()
  const canSelect = selectable && !!onSelectToggle
  const toggle = (shiftKey: boolean) => onSelectToggle?.(deck.deckId, shiftKey)
  const { title } = deckDisplay(deck.name)

  function handleCardClick(e: React.MouseEvent) {
    if (canSelect && selectionMode) { toggle(e.shiftKey); return }
    onOpen(deck.deckId)
  }
  function handleCardKeyDown(e: React.KeyboardEvent) {
    // Keys pressed on the card's own controls (and its menu, which bubbles here through the
    // portal) belong to them: Enter on "Deck actions" opens the menu, not the deck.
    if (e.target !== e.currentTarget) return
    if (canSelect && selectionMode && (e.key === "Enter" || e.key === " ")) {
      e.preventDefault()
      toggle(e.shiftKey)
      return
    }
    if (e.key === "Enter") onOpen(deck.deckId)
  }

  return (
    <div
      role="button"
      tabIndex={0}
      aria-pressed={canSelect && selectionMode ? selected : undefined}
      onClick={handleCardClick}
      onKeyDown={handleCardKeyDown}
      // Shift-click range selection must not start a text selection.
      onMouseDown={(e) => { if (canSelect && e.shiftKey) e.preventDefault() }}
      className="animate-card-in group relative cursor-pointer outline-none focus-visible:[&>.deck-thumb]:ring-2 focus-visible:[&>.deck-thumb]:ring-ring"
      title={deck.name}
      style={{ "--delay": `${index * 60}ms` } as React.CSSProperties}
    >

      {/* Selection checkbox */}
      {canSelect && (
        <button
          type="button"
          role="checkbox"
          aria-checked={selected}
          aria-label={t("selectDeck", { name: deck.name })}
          tabIndex={-1}
          onClick={(e) => { e.preventDefault(); e.stopPropagation(); toggle(e.shiftKey) }}
          onMouseDown={(e) => { if (e.shiftKey) e.preventDefault() }}
          className={`absolute top-2.5 left-2.5 z-10 flex h-6 w-6 items-center justify-center rounded-md border backdrop-blur-md transition-all ${
            selected
              ? "border-primary bg-primary text-primary-foreground opacity-100"
              : `border-white/60 bg-black/40 text-transparent hover:border-white ${selectionMode ? "opacity-100" : "sm:opacity-0 sm:group-hover:opacity-100 focus-visible:opacity-100"}`
          }`}
        >
          <Check className="h-3.5 w-3.5" strokeWidth={3} aria-hidden="true" />
        </button>
      )}

      {/* Action buttons (hidden while selecting — the card itself is the control) */}
      {!(canSelect && selectionMode) && (
      <div className="absolute top-2.5 right-2.5 z-10 flex items-center gap-0.5">
        {!IS_LOCAL && (
        <button
          onClick={(e) => {
            e.preventDefault()
            e.stopPropagation()
            navigator.vibrate?.(10)
            onToggleFavorite?.(deck.deckId, isFavorite ? "remove" : "add")
          }}
          className={`p-1.5 rounded-md bg-black/45 backdrop-blur-md transition-all flex items-center justify-center ${
            isFavorite
              ? "text-brand-amber"
              : "text-white/80 sm:opacity-0 sm:group-hover:opacity-100 hover:text-brand-amber"
          }`}
          aria-label={isFavorite ? t("removeFromFavorites") : t("addToFavorites")}
          aria-pressed={isFavorite}
        >
          <Star className={`h-3.5 w-3.5 ${isFavorite ? "fill-current" : ""}`} strokeWidth={isFavorite ? 0 : 1.5} />
        </button>
        )}

        <DropdownMenu>
          <DropdownMenuTrigger asChild>
            <button
              onClick={(e) => { e.preventDefault(); e.stopPropagation() }}
              className="p-1.5 rounded-md bg-black/45 backdrop-blur-md transition-all flex items-center justify-center text-white/80 sm:opacity-0 sm:group-hover:opacity-100 focus-visible:opacity-100 hover:text-white"
              aria-label={t("deckActions")}
            >
              <MoreHorizontal className="h-3.5 w-3.5" />
            </button>
          </DropdownMenuTrigger>
          <DropdownMenuContent
            align="end"
            className="w-max"
            onClick={(e) => e.stopPropagation()}
          >
            <DropdownMenuItem
              onClick={() => navigator.clipboard.writeText(`${window.location.origin}/decks#${deck.deckId}`)}
            >
              <Link className="h-3.5 w-3.5" />
              {t("copyUrl")}
            </DropdownMenuItem>
            {onOpenFolder && IS_LOCAL && (
              <DropdownMenuItem onClick={() => onOpenFolder(deck.deckId)}>
                <FolderOpen className="h-3.5 w-3.5" />
                {t("openFolder")}
              </DropdownMenuItem>
            )}
            {onOpenPptx && IS_LOCAL && (
              <DropdownMenuItem disabled={!deck.hasPptx} onSelect={() => onOpenPptx(deck.deckId)}>
                <FolderOpen className="h-3.5 w-3.5" />
                {t("openPptx")}
              </DropdownMenuItem>
            )}
            {onDownload && (
              <>
                <DropdownMenuItem
                  disabled={!deck.hasPptx || deck.speakerNotes === "markdown"}
                  onSelect={() => onDownload(deck.deckId, true)}
                  aria-label={t("downloadPptxWithNotesAria", { name: deck.name })}
                >
                  <Download className="h-3.5 w-3.5" />
                  {t("downloadPptxWithNotes")}
                </DropdownMenuItem>
                <DropdownMenuItem
                  disabled={!deck.hasPptx}
                  onSelect={() => onDownload(deck.deckId, false)}
                  aria-label={t("downloadPptxWithoutNotesAria", { name: deck.name })}
                >
                  <Download className="h-3.5 w-3.5" />
                  {t("downloadPptxWithoutNotes")}
                </DropdownMenuItem>
              </>
            )}
            <CloudOnly>
            {isOwner && onToggleVisibility && (
              <>
                <DropdownMenuSeparator />
                <DropdownMenuItem
                  onClick={() => onToggleVisibility(deck.deckId, deck.visibility === "public" ? "private" : "public")}
                >
                  {deck.visibility === "public" ? <Lock className="h-3.5 w-3.5" /> : <Building2 className="h-3.5 w-3.5" />}
                  {deck.visibility === "public" ? t("makePrivate") : t("makeInternal")}
                </DropdownMenuItem>
              </>
            )}
            </CloudOnly>
            {isOwner && onDelete && (
              <>
                <DropdownMenuSeparator />
                <DropdownMenuItem
                  onClick={() => onDelete(deck.deckId)}
                  className="text-danger-text focus:text-danger-text focus:bg-danger/10"
                >
                  <Trash2 className="h-3.5 w-3.5" />
                  {t("delete")}
                </DropdownMenuItem>
              </>
            )}
          </DropdownMenuContent>
        </DropdownMenu>
      </div>
      )}

      {/* Thumbnail — the slide itself is the object you pick up */}
      <div className={`deck-thumb aspect-video relative overflow-hidden rounded-lg transition-all duration-300 ease-out motion-reduce:transition-none ${
        selected
          ? "ring-2 ring-brand-teal shadow-[var(--shadow-lift)] scale-[0.98]"
          : "ring-1 ring-border shadow-[var(--shadow-slide)] group-hover:-translate-y-1 group-hover:shadow-[var(--shadow-lift)] motion-reduce:group-hover:translate-y-0"
      }`}>
        {deck.thumbnailUrl && isHtmlPreview(deck.thumbnailUrl) ? (
          <HtmlSlideFrame
            src={deck.thumbnailUrl}
            title={t("previewAlt", { name: title })}
            fit="cover"
            className=""
          />
        ) : deck.thumbnailUrl ? (
          <img
            src={deck.thumbnailUrl}
            alt={t("previewAlt", { name: title })}
            loading="lazy"
            className="w-full h-full object-cover"
          />
        ) : (
          <div className="w-full h-full" style={{ background: meshGradient(deck.deckId) }}>
            <div
              className="absolute inset-0 opacity-[0.03]"
              style={{
                backgroundImage: "linear-gradient(var(--foreground) 1px, transparent 1px), linear-gradient(90deg, var(--foreground) 1px, transparent 1px)",
                backgroundSize: "40px 40px",
              }}
            />
          </div>
        )}
        {/* Badges */}
        <div className="absolute bottom-2.5 left-3 flex items-center gap-1.5">
          <CloudOnly>
          {(deck.visibility || "private") === "public" ? (
            <div className="flex items-center gap-1 px-2 py-0.5 rounded-md text-[11px] font-medium backdrop-blur-md"
              style={{ background: "oklch(0.55 0.15 160 / 0.35)", color: "oklch(0.9 0.1 160)" }}>
              <Building2 className="h-2.5 w-2.5" />
              {t("internal")}
            </div>
          ) : (
            <div className="flex items-center gap-1 px-2 py-0.5 rounded-md text-[11px] font-medium text-foreground-secondary bg-black/50 backdrop-blur-md">
              <Lock className="h-2.5 w-2.5" />
              {t("private")}
            </div>
          )}
          </CloudOnly>
        </div>
      </div>

      {/* Meta */}
      <div className="pt-3 px-0.5">
        <h3 className="text-[15px] font-semibold text-foreground truncate leading-snug tracking-[-0.015em]">
          {title}
        </h3>
        <div className="flex items-center gap-1.5 mt-1 text-xs text-foreground-muted">
          <span className="inline-flex items-center gap-1"><Layers className="h-3 w-3" aria-hidden="true" />{t("slideCountShort", { count: deck.slideCount })}</span>
          {deck.owner && <><span aria-hidden="true">·</span><span>{deck.owner}</span></>}
          {deck.updatedAt && <><span aria-hidden="true">·</span><span>{formatDate(deck.updatedAt, locale)}</span></>}
        </div>
      </div>
    </div>
  )
}
