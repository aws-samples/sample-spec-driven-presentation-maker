// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * ArtPanel — the Art direction tab, in three states:
 *
 * - result: the deck's style as its sample slides, numbered (`StyleSlides`), their count, and
 *   "Change style" when a style can be chosen here; an art direction of the older form
 *   (art-direction.md) is drawn as a document;
 * - gallery: the styles to choose from (`Gallery`), when a style can be chosen and the deck has
 *   none yet, or the reader pressed "Change style";
 * - preview: every slide of the style pressed in the gallery, with Select and Back.
 *
 * Esc steps back: from the preview to the gallery, from the gallery to the result. The
 * templates (`TemplatePicker`) stay above whichever state is shown.
 *
 * The art direction is read (`loadArtDirection`) when the tab is shown and again when its stamp
 * changes while it is; a failure is not read again until the tab is shown again or Retry. The
 * styles and the templates are read once, the first time they are shown, and kept while the
 * panel lives. A choice goes to the chat (`chooseStyle`, `chooseTemplate`): "inserted" (into the
 * chat's input) shows nothing, as the reader sees it there.
 *
 * Without the ports to choose, and no style yet: "No art direction yet", or, while the agent
 * works, the dots of the art direction being made.
 */

"use client"

import { useCallback, useEffect, useMemo, useRef, useState } from "react"
import { ArrowLeft, Palette } from "lucide-react"
import { useTranslations } from "next-intl"
import type { ArtDirection, DeckPorts, DeckSnapshot, Delivery, StyleParts } from "@/deck-surface/ports"
import { Markdown } from "@/deck-surface/markdown/Markdown"
import { lexMarkdown } from "@/deck-surface/markdown/tokens"
import { useSurfaceKeys } from "@/deck-surface/state/keys"
import { FitToggle, type Fit } from "@/deck-surface/ui/FitToggle"
import { useNotice } from "@/deck-surface/ui/Notice"
import { ArtWaiting } from "./ArtWaiting"
import { Failure, Reading } from "./Failure"
import { Gallery } from "./Gallery"
import { slideDocument } from "./styleDocument"
import { StylePreview } from "./StylePreview"
import { StyleSlides } from "./StyleSlides"
import { TemplatePicker } from "./TemplatePicker"
import { reasonOf, useLoad } from "./useLoad"

export interface ArtPanelProps {
  /** null while there is no deck yet. */
  snapshot: DeckSnapshot | null
  ports: DeckPorts | null
  /** The agent is working: an art direction that is not there yet is being made. */
  busy: boolean
  /** The tab is shown. The panel may stay drawn (hidden) under another tab, keeping what it read. */
  active: boolean
  placement?: "fill" | "content"
  /** In an inline view that is not wide: the samples keep to the Slides tab's height, or are shown whole. */
  fit?: Fit
}

type Mode = { kind: "result" } | { kind: "gallery"; asked: boolean } | { kind: "preview"; name: string }

/** Whether a key press belongs to a field (the chat box, a comment) rather than the panel. */
function typing(target: EventTarget | null): boolean {
  const el = target as HTMLElement | null
  return !!el && (el.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(el.tagName ?? ""))
}

export function ArtPanel({ snapshot, ports, busy, active, placement = "fill", fit }: ArtPanelProps) {
  const t = useTranslations("deckSurface.art")
  const notify = useNotice()
  const stamp = snapshot?.artDirection ?? null
  const hasArt = stamp !== null
  const choosable = !!(ports?.listStyles && ports.loadStyle && ports.chooseStyle)
  const templatable = !!(ports?.listTemplates && ports.chooseTemplate)

  /* ── The deck's art direction: read when shown, again when its stamp changes ── */
  const loadArt = ports?.loadArtDirection
  const readArt = useMemo(() => (loadArt && stamp !== null ? () => loadArt(stamp) : undefined), [loadArt, stamp])
  const art = useLoad<ArtDirection>(readArt, active && hasArt, stamp ?? "")
  // Shown again after a failure: read again (Retry, without being asked).
  const wasActive = useRef(active)
  const retryArt = art.retry
  const artFailed = art.load?.kind === "failed"
  useEffect(() => {
    if (active && !wasActive.current && artFailed) retryArt()
    wasActive.current = active
  }, [active, artFailed, retryArt])
  // While a new stamp is read, the last art direction stays.
  const [lastArt, setLastArt] = useState<ArtDirection | null>(null)
  const readyArt = art.load?.kind === "ready" ? art.load.value : null
  if (readyArt && readyArt !== lastArt) setLastArt(readyArt)
  const shownArt: ArtDirection | null = !hasArt || !loadArt ? { kind: "none" } : readyArt ?? lastArt

  /* ── Which state ── */
  const [mode, setMode] = useState<Mode>(() => (hasArt || !choosable ? { kind: "result" } : { kind: "gallery", asked: false }))
  const [seenArt, setSeenArt] = useState(hasArt)
  if (seenArt !== hasArt) {
    setSeenArt(hasArt)
    // A style arrived while the gallery was shown unasked: show it. The style went: offer the gallery.
    if (hasArt && mode.kind === "gallery" && !mode.asked) setMode({ kind: "result" })
    if (!hasArt && mode.kind === "result" && choosable) setMode({ kind: "gallery", asked: false })
  }
  const galleryShown = mode.kind === "gallery" || mode.kind === "preview"

  /* ── The styles, their covers and the one previewed ── */
  const styles = useLoad(ports?.listStyles, active && choosable && galleryShown, "styles")
  const templates = useLoad(ports?.listTemplates, active && templatable, "templates")
  const [covers, setCovers] = useState<ReadonlyMap<string, string | null>>(new Map())
  const read = useRef(new Map<string, Promise<StyleParts>>())
  const loadStyle = ports?.loadStyle
  const styleParts = useCallback((name: string): Promise<StyleParts> => {
    let parts = read.current.get(name)
    if (!parts) {
      parts = loadStyle!(name)
      parts.catch(() => read.current.delete(name))
      read.current.set(name, parts)
    }
    return parts
  }, [loadStyle])
  const askCover = useCallback((name: string) => {
    if (!loadStyle) return
    styleParts(name).then(
      (parts) => setCovers((now) => new Map(now).set(name, parts.slides.length > 0 ? slideDocument(parts, 0) : null)),
      () => setCovers((now) => new Map(now).set(name, null)),
    )
  }, [loadStyle, styleParts])
  const previewName = mode.kind === "preview" ? mode.name : null
  const readPreview = useMemo(() => (previewName !== null && loadStyle ? () => styleParts(previewName) : undefined), [previewName, loadStyle, styleParts])
  const preview = useLoad(readPreview, active, previewName ?? "")

  /* ── A choice goes to the chat ── */
  const deliver = useCallback(async (choose: () => Promise<Delivery>) => {
    try {
      const delivery = await choose()
      if (delivery === "sent") notify({ kind: "success", text: t("sent") })
      else if (delivery === "handed") notify({ kind: "success", text: t("handed") })
    } catch (error) {
      notify({ kind: "error", text: t("chooseFailed", { reason: reasonOf(error) }) })
    }
  }, [notify, t])
  const select = (name: string) => {
    const choose = ports?.chooseStyle
    if (choose) void deliver(() => choose(name))
    setMode(hasArt ? { kind: "result" } : { kind: "gallery", asked: false })
  }
  const chooseTemplate = ports?.chooseTemplate
  const pickTemplate = (name: string) => { if (chooseTemplate) void deliver(() => chooseTemplate(name)) }

  /* ── Esc steps back ── */
  const rootRef = useRef<HTMLDivElement>(null)
  useSurfaceKeys(({ event, active: focus }) => {
    if (event.key !== "Escape" || typing(focus)) return
    if (mode.kind === "preview") setMode({ kind: "gallery", asked: true })
    else if (mode.kind === "gallery" && hasArt) setMode({ kind: "result" })
  }, { enabled: active, scope: rootRef })

  /* ── What is drawn ── */
  let body
  if (mode.kind === "preview") {
    body = (
      <StylePreview
        name={mode.name}
        parts={preview.load}
        placement={placement}
        onBack={() => setMode({ kind: "gallery", asked: true })}
        onSelect={() => select(mode.name)}
        onRetry={preview.retry}
      />
    )
  } else if (mode.kind === "gallery" && choosable) {
    body = (
      <div>
        <div className="flex items-center justify-between gap-3 border-b border-border px-6 py-3">
          <div className="min-w-0">
            <h2 className="text-sm font-semibold">{t("chooseStyle")}</h2>
            <p className="mt-0.5 text-xs text-foreground-muted">{t("clickToPreview")}</p>
          </div>
          {hasArt && (
            <button
              type="button"
              onClick={() => setMode({ kind: "result" })}
              className="inline-flex flex-none items-center gap-1.5 rounded-lg border border-border px-3 py-1.5 text-xs text-foreground-muted transition-colors hover:bg-foreground/[0.06] hover:text-foreground"
            >
              <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
              {t("backToArtDirection")}
            </button>
          )}
        </div>
        <div className="p-6">
          <Gallery
            styles={styles.load}
            covers={covers}
            onPick={(name) => setMode({ kind: "preview", name })}
            onVisible={askCover}
            onRetry={styles.retry}
          />
        </div>
      </div>
    )
  } else {
    body = (
      <Result
        art={shownArt}
        failed={art.load?.kind === "failed" ? art.load.message : null}
        onRetry={art.retry}
        busy={busy}
        onChange={choosable ? () => setMode({ kind: "gallery", asked: true }) : undefined}
        openLink={ports?.openLink}
        placement={placement}
        fit={fit}
      />
    )
  }

  return (
    <div ref={rootRef} hidden={!active} data-art-panel={mode.kind} className="flex min-h-0 flex-1 flex-col overflow-y-auto overflow-x-hidden">
      <TemplatePicker
        template={snapshot?.template ?? null}
        templates={templatable ? templates.load : undefined}
        onChoose={templatable ? pickTemplate : undefined}
        onRetry={templates.retry}
      />
      <div className="flex min-h-0 flex-1 flex-col">{body}</div>
    </div>
  )
}

interface ResultProps {
  /** null while the art direction is read for the first time. */
  art: ArtDirection | null
  /** Why the last read failed. */
  failed: string | null
  onRetry(): void
  busy: boolean
  onChange?(): void
  openLink?(url: string): void
  placement: "fill" | "content"
  fit?: Fit
}

function Result({ art, failed, onRetry, busy, onChange, openLink, placement, fit }: ResultProps) {
  const t = useTranslations("deckSurface.art")
  const states = useTranslations("deckSurface.states")
  const tokens = useMemo(() => (art?.kind === "markdown" ? lexMarkdown(art.text) : []), [art])
  if (failed !== null && !art) return <Failure what={t("loadFailed")} reason={failed} onRetry={onRetry} />
  if (!art) return <Reading label={t("loading")} />
  if (art.kind === "none") {
    return (
      <div className="flex flex-1 flex-col items-center justify-center px-6 py-20 text-center">
        {busy ? <ArtWaiting /> : <p className="text-sm text-foreground-muted">{states("noArtDirection")}</p>}
      </div>
    )
  }
  const count = art.kind === "slides" ? art.parts.slides.length : 0
  return (
    <section className="px-6 pb-6 pt-4">
      {/* Inline, the samples' grid sets its own width (at most 1120 px when wide: StyleSlides). */}
      <div className={`mx-auto ${placement === "content" ? "max-w-[1120px]" : "max-w-4xl"}`}>
        <div className="mb-3 flex items-center justify-between gap-3">
          <div className="flex items-baseline gap-2.5">
            <h3 className="text-xs font-semibold uppercase tracking-wider text-foreground-muted">{t("styleTitle")}</h3>
            {count > 0 && <span className="text-xs text-foreground-muted">{t("sampleCount", { count })}</span>}
          </div>
          <div className="flex flex-none items-center gap-2">
            {fit && <FitToggle fit={fit} />}
            {onChange && (
              <button
                type="button"
                onClick={onChange}
                className="inline-flex items-center gap-1.5 rounded-lg border border-border px-3 py-1.5 text-xs text-foreground-muted transition-colors hover:bg-foreground/[0.06] hover:text-foreground"
              >
                <Palette className="h-3.5 w-3.5" aria-hidden="true" />
                {t("changeStyle")}
              </button>
            )}
          </div>
        </div>
        {failed !== null && <Failure what={t("loadFailed")} reason={failed} onRetry={onRetry} />}
        {art.kind === "slides" ? (
          <StyleSlides parts={art.parts} name={t("deckStyle")} placement={placement} />
        ) : (
          <article data-art-markdown="" data-surface="doc" className="mx-auto max-w-[46rem] min-w-0 wrap-break-word">
            <Markdown tokens={tokens} openLink={openLink} />
          </article>
        )}
      </div>
    </section>
  )
}
