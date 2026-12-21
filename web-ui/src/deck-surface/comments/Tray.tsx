// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * Tray — the comments not sent yet, and the one place they are sent from (the 修正依頼 block
 * of the mock).
 *
 * Beside the stage (`side`, the surface 1100 px and wider) it is a panel that is always open:
 * the title row, the list, a note for the whole request, why sending waits, and 修正を依頼 at
 * the bottom. Under the stage it is the title row (title, count, 修正を依頼, the chevron) with
 * the list and the note opening below it; it starts closed and the stage gives up the height
 * it takes. A row brings its slide onto the stage and opens its card.
 *
 * Sending: `submit` (the `submitComments` port) takes the comments out of the drafts and empties
 * the note; `tellChat` hands the message to the chat with `onTurnFailed`, and the button stays
 * busy until it resolves. Then a line in the tray says so: 修正を依頼しました for 6 s, or, when
 * the message was only handed to the host's input, that and 下書きに戻す for 20 s. The comments
 * go back into the drafts (in front of any drawn since, the note only into an empty field) once
 * per send: when `tellChat` throws (an error notice with the reason), when 下書きに戻す is
 * pressed, or when the turn the message began fails (an error notice that stays until closed).
 * A restore after the tray is gone writes the drafts of that deck to the storage and says nothing.
 */

"use client"

import { useCallback, useEffect, useRef, useState, type KeyboardEvent } from "react"
import { AutosizeTextarea } from "@/deck-surface/ui/AutosizeTextarea"
import { useTranslations } from "next-intl"
import { Check, ChevronUp, Trash2 } from "lucide-react"
import type { DeckPorts } from "@/deck-surface/ports"
import { useNotice } from "@/deck-surface/ui/Notice"
import { MentionText } from "./MentionText"
import { useReview, type SubmittedReview } from "./ReviewProvider"
import { MAX_COMMENTS, MAX_NOTE_CHARS, stripWhitespace } from "./limits"

/** How long the line after a send stays: in the chat, and handed to the host's input (with 下書きに戻す). */
export const SENT_LINE_MS = 6000
export const HANDED_LINE_MS = 20000

interface TrayProps {
  /** Beside the stage, always open; else under it. */
  side: boolean
  /** The `tellChat` port; without it nothing is drawn. */
  tellChat: DeckPorts["tellChat"]
  /** Each new value opens the tray and brings it into view (`DeckSurfaceHandle.showComments`, the count button). */
  openSignal?: number
  /** Whether the title row is in view (a tray under the stage only; one beside it is always in view). */
  onHeaderVisible?(visible: boolean): void
}

type Line = { kind: "sent" } | { kind: "handed"; restore(): boolean }

export function Tray({ side, tellChat, openSignal = 0, onHeaderVisible }: TrayProps) {
  const t = useTranslations("deckSurface.comments")
  const review = useReview()
  const notify = useNotice()
  const [open, setOpen] = useState(false)
  const [note, setNote] = useState("")
  const [sending, setSending] = useState(false)
  const [line, setLine] = useState<Line | null>(null)
  const headerRef = useRef<HTMLDivElement>(null)
  const mounted = useRef(false)
  const lastError = useRef<(() => void) | null>(null)
  useEffect(() => {
    mounted.current = true
    return () => { mounted.current = false }
  }, [])

  const present = !!review?.enabled && !!tellChat
  const drafts = review?.enabled ? review.readyDrafts : []
  const count = drafts.length
  const shown = side || (open && count > 0)

  /* ── Opened from outside ── */
  const seenSignal = useRef(openSignal)
  useEffect(() => {
    if (openSignal === seenSignal.current) return
    seenSignal.current = openSignal
    setOpen(true)
    headerRef.current?.scrollIntoView?.({ block: "nearest", behavior: "smooth" })
  }, [openSignal])

  /* ── The line after a send leaves by itself ── */
  useEffect(() => {
    if (!line) return
    const timer = setTimeout(() => setLine(null), line.kind === "sent" ? SENT_LINE_MS : HANDED_LINE_MS)
    return () => clearTimeout(timer)
  }, [line])

  /* ── Whether the title row is in view (the count button beside "Comment" depends on it) ── */
  useEffect(() => {
    const el = headerRef.current
    if (!onHeaderVisible) return
    if (side || !el || typeof IntersectionObserver === "undefined") {
      onHeaderVisible(true)
      return
    }
    const observer = new IntersectionObserver((entries) => {
      const entry = entries[entries.length - 1]
      if (entry) onHeaderVisible(entry.intersectionRatio >= 1)
    }, { threshold: [0, 1] })
    observer.observe(el)
    return () => observer.disconnect()
  }, [side, onHeaderVisible, present])

  const send = useCallback(async () => {
    if (!review || !tellChat || sending) return
    setSending(true)
    const sentNote = note
    let created: SubmittedReview
    try {
      created = await review.submit(note)
    } catch (err) {
      if (mounted.current) {
        setSending(false)
        notify({ kind: "error", text: t("submitFailed", { reason: reason(err) }) })
      }
      return
    }
    lastError.current?.()
    lastError.current = null
    if (mounted.current) setNote("")
    let restored = false
    // Once per send; the tray's own parts only while it is there.
    const restore = () => {
      if (restored) return false
      restored = true
      created.restore()
      if (mounted.current) setNote((current) => (stripWhitespace(current) ? current : sentNote))
      return true
    }
    const onTurnFailed = () => {
      if (!restore() || !mounted.current) return
      setLine(null)
      notify({ kind: "error", text: t("turnFailedRestored") })
    }
    try {
      const delivery = await tellChat({ text: created.message }, { onTurnFailed })
      if (mounted.current && !restored) setLine(delivery === "handed" ? { kind: "handed", restore } : { kind: "sent" })
    } catch (err) {
      if (restore() && mounted.current) lastError.current = notify({ kind: "error", text: t("chatFailed", { reason: reason(err) }) })
    } finally {
      if (mounted.current) setSending(false)
    }
  }, [review, tellChat, sending, note, notify, t])

  if (!present || !review || !tellChat) return null

  const canSend = review.canSubmit(note) && !review.agentBusy && !sending
  const hint = count === 0 ? null
    : review.full ? t("full", { max: MAX_COMMENTS })
      : review.agentBusy ? t("busyHint")
        : !review.canSubmit(note) ? t("needsTextHint") : null
  const names = new Set(review.drafts.map((d) => d.name))
  const slideLabel = (slug: string) => {
    const i = review.slugs.indexOf(slug)
    return i >= 0 ? t("slide", { n: i + 1 }) : slug
  }
  // Under the stage with nothing in it, the row keeps its place (the stage does not jump when the first frame is drawn).
  const idle = !side && count === 0 && !line

  const sendButton = (
    <button
      type="button"
      onClick={() => { void send() }}
      disabled={!canSend}
      aria-busy={sending}
      className={`inline-flex h-8 flex-none items-center justify-center rounded-lg bg-human px-3 text-sm font-medium text-human-ink transition-opacity disabled:cursor-default disabled:opacity-40 ${side ? "mx-2 mb-2" : ""}`}
    >
      {t("send")}
    </button>
  )

  const title = (
    <>
      <span className="h-[7px] w-[7px] flex-none rounded-full bg-human" aria-hidden />
      <span className="flex-none text-sm font-semibold text-human-text">{t("draftTitle")}</span>
      {!(line && count === 0) && <span className="flex-none text-xs tabular-nums text-foreground-secondary">{t("draftCount", { count })}</span>}
      {/* Always in the document, empty without a line: a live region added with its words is not read by every screen reader. */}
      <span role="status" className={line ? "flex min-w-0 items-center gap-1.5 text-xs text-foreground-secondary" : "sr-only"} data-review-tray-line={line?.kind}>
        {line && (
          <>
            <Check className="h-3.5 w-3.5 flex-none" aria-hidden />
            <span className="truncate">{line.kind === "sent" ? t("sent") : t("handed")}</span>
          </>
        )}
      </span>
    </>
  )

  return (
    <section
      aria-label={t("draftTitle")}
      data-surface="tray"
      data-review-tray={side ? "side" : "bottom"}
      data-open={shown ? "true" : "false"}
      className={`min-w-0 rounded-[9px] bg-human/8 ring-1 ring-inset ring-human/28 ${side ? "flex min-h-0 flex-1 flex-col" : "flex-none"} ${idle ? "invisible" : ""}`}
    >
      <div ref={headerRef} className="flex min-h-10 min-w-0 items-center gap-2 pr-1.5">
        {side ? (
          <div className="flex min-w-0 flex-1 items-center gap-2 py-2 pl-2.5">{title}</div>
        ) : (
          <button
            type="button"
            onClick={() => { if (count > 0) setOpen((v) => !v) }}
            aria-expanded={shown}
            title={shown ? t("hideComments") : t("showComments")}
            className="flex h-10 min-w-0 flex-1 items-center gap-2 rounded-[9px] pl-2.5 text-left"
          >
            {title}
          </button>
        )}
        {line?.kind === "handed" && (
          <button
            type="button"
            onClick={() => { if (line.restore()) setLine(null) }}
            className="inline-flex h-8 flex-none items-center rounded-lg px-2.5 text-xs text-foreground hover:bg-background-hover"
          >
            {t("restoreDrafts")}
          </button>
        )}
        {!side && count > 0 && sendButton}
        {!side && count > 0 && (
          <button
            type="button"
            onClick={() => setOpen((v) => !v)}
            aria-label={shown ? t("hideComments") : t("showComments")}
            title={shown ? t("hideComments") : t("showComments")}
            className="inline-flex h-7 w-7 flex-none items-center justify-center rounded-md text-foreground-muted hover:bg-background-hover hover:text-foreground"
          >
            <ChevronUp className={`h-4 w-4 transition-transform duration-150 ${shown ? "rotate-180" : ""}`} aria-hidden />
          </button>
        )}
      </div>
      {shown && (
        <div className={`min-w-0 border-t border-human/18 ${side ? "flex min-h-0 flex-1 flex-col" : ""}`}>
          {count > 0 ? (
            <div className={`overflow-auto p-1 ${side ? "min-h-0 flex-1" : "max-h-[172px]"}`}>
              {drafts.map((d) => {
                const focus = () => review.focusFrame(d.name)
                const onKeyDown = (e: KeyboardEvent<HTMLDivElement>) => {
                  if (e.target !== e.currentTarget || (e.key !== "Enter" && e.key !== " ")) return
                  e.preventDefault()
                  focus()
                }
                return (
                  <div
                    key={d.name}
                    role="button"
                    tabIndex={0}
                    aria-label={t("frameLabel", { name: d.name })}
                    onClick={focus}
                    onKeyDown={onKeyDown}
                    onMouseEnter={() => review.setHighlight(d.name)}
                    onMouseLeave={() => review.setHighlight(null)}
                    data-review-tray-row={d.name}
                    className={`group/row flex cursor-pointer items-start gap-2.5 rounded-lg hover:bg-background-hover focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-human/45 ${side ? "p-2" : "px-2 py-1.5"}`}
                  >
                    <span className="inline-flex h-5 flex-none items-center rounded-[5px] bg-human px-[7px] text-xs font-bold text-human-ink">{d.name}</span>
                    <div className={`min-w-0 flex-1 ${side ? "" : "flex items-baseline gap-3"}`}>
                      {d.text ? (
                        <div className={`min-w-0 whitespace-pre-wrap break-words text-sm leading-relaxed ${side ? "" : "line-clamp-2 flex-1"}`}>
                          <MentionText text={d.text} exists={(n) => names.has(n)} />
                        </div>
                      ) : (
                        <div className={`text-sm leading-relaxed text-foreground-muted ${side ? "" : "flex-1"}`}>{t("noComment")}</div>
                      )}
                      <div className="flex-none text-xs text-foreground-muted">{slideLabel(d.slide)}</div>
                    </div>
                    <button
                      type="button"
                      onClick={(e) => { e.stopPropagation(); review.deleteFrame(d.name) }}
                      aria-label={t("deleteLabel")}
                      title={t("deleteLabel")}
                      className="-mr-0.5 -mt-0.5 inline-flex h-6 w-6 flex-none items-center justify-center rounded-md text-foreground-muted opacity-0 hover:bg-background-hover hover:text-foreground focus-visible:opacity-100 group-hover/row:opacity-100"
                    >
                      <Trash2 className="h-3.5 w-3.5" aria-hidden />
                    </button>
                  </div>
                )
              })}
            </div>
          ) : (
            <p className="min-h-0 flex-1 p-3 text-xs leading-relaxed text-foreground-muted">{t("trayEmpty")}</p>
          )}
          {count > 0 && (
            <div className="px-2 pb-2 pt-1">
              <AutosizeTextarea
                name="note"
                value={note}
                onChange={(e) => setNote(e.target.value)}
                maxLength={MAX_NOTE_CHARS}
                minRows={1}
                maxRows={5}
                aria-label={t("noteLabel")}
                placeholder={t("notePlaceholder")}
                className="block w-full resize-none rounded-lg border border-border-hover bg-background px-2.5 py-1.5 text-sm leading-normal text-foreground outline-none placeholder:text-foreground-muted focus:border-human/55"
              />
            </div>
          )}
        </div>
      )}
      {hint && <p className="px-2.5 pb-2 text-xs text-foreground-muted" data-review-tray-hint="">{hint}</p>}
      {side && sendButton}
    </section>
  )
}

/** A failure's reason, as a person reads it. */
function reason(err: unknown): string {
  return err instanceof Error ? err.message : String(err)
}
