// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * What `check_specs` says about the outline, in the outline's top row (design §6.11), for an
 * outer part that passes the check (the deck viewer; the Web UI passes none):
 *
 * - `CheckBadge`: errors n, warnings n, or checked; it opens and closes the list. The list is
 *   open while there are errors (they hold up "Outline looks good"), closed otherwise.
 * - `CheckList`: one line per kind of finding, with the slides it names as chips that select
 *   their row; a note on what errors and warnings mean.
 * - `ProceedButton`: "Outline looks good" tells the chat to go on with the outline as it is.
 *   It acts only while the check passes, nothing is unsent and the agent is not at work;
 *   otherwise it stays focusable (`aria-disabled`) and describes why it does not act, so the
 *   reason reaches the keyboard and screen readers, not only a pointer's tooltip.
 *
 * `LEVEL` is each level's icon and colour, used by the badge, the list, and the outline's rows
 * and detail: a cross for errors, a triangle for warnings, both unlike the "Needs a look" circle.
 */

"use client"

import { useId } from "react"
import { Check, CircleX, TriangleAlert } from "lucide-react"
import { useTranslations } from "next-intl"
import type { DeckPorts, SpecCheck } from "@/deck-surface/ports"
import { useNotice } from "@/deck-surface/ui/Notice"
import type { FindingGroup } from "./findings"

export const CHECK_LIST_ID = "outline-check-findings"

export const LEVEL = {
  error: { Icon: CircleX, text: "text-danger-text" },
  warning: { Icon: TriangleAlert, text: "text-warning-text" },
} as const

export function CheckBadge({ check, open, onToggle }: { check: SpecCheck; open: boolean; onToggle(): void }) {
  const t = useTranslations("deckSurface.outline")
  const errors = check.errors.length
  const warnings = check.warnings.length
  const tone = errors ? LEVEL.error.text : warnings ? LEVEL.warning.text : "text-foreground-muted"
  const Icon = errors ? LEVEL.error.Icon : warnings ? LEVEL.warning.Icon : Check
  return (
    <button
      type="button"
      onClick={onToggle}
      aria-expanded={open}
      aria-controls={CHECK_LIST_ID}
      data-surface-check={errors ? "error" : warnings ? "warning" : "ok"}
      className={`inline-flex h-7 flex-none items-center gap-1.5 rounded-full border border-border px-2.5 text-xs transition-colors hover:bg-background-hover focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring ${tone}`}
    >
      <Icon className="h-3.5 w-3.5" aria-hidden />
      {errors ? t("checkErrors", { count: errors }) : warnings ? t("checkWarnings", { count: warnings }) : t("checkPassed")}
    </button>
  )
}

export function CheckList({ check, groups, onPick }: { check: SpecCheck; groups: FindingGroup[]; onPick(slug: string): void }) {
  const t = useTranslations("deckSurface.outline")
  return (
    <div id={CHECK_LIST_ID} data-surface-check-list="" className="mx-6 mb-2 max-h-44 flex-none overflow-y-auto rounded-lg border border-border px-3 py-2 text-xs">
      {groups.length === 0 && <p className="text-foreground-muted">{t("checkNothing")}</p>}
      <ul>
        {groups.map((group) => {
          const { Icon, text } = LEVEL[group.level]
          const named = group.items.filter((one) => one.slug)
          return (
            <li key={`${group.level}:${group.kind}`} className="flex items-baseline gap-2 border-t border-border py-1.5 first:border-t-0">
              <Icon className={`h-3.5 w-3.5 flex-none self-center ${text}`} aria-label={t(group.level === "error" ? "checkError" : "checkWarning")} />
              <div className="min-w-0 flex-1 leading-relaxed text-foreground-secondary">
                <p className="wrap-break-word">{group.kind}</p>
                {named.length > 0 && (
                  <div className="mt-1 flex flex-wrap gap-1">
                    {named.map((one, i) => (
                      <button
                        key={`${one.slug}:${i}`}
                        type="button"
                        onClick={() => onPick(one.slug!)}
                        title={one.line !== null ? t("checkAtLine", { line: one.line }) : one.text}
                        className="rounded-md border border-border px-1.5 font-mono text-[11px] text-foreground-muted transition-colors hover:border-human hover:text-human-text focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                      >
                        {one.slug}
                      </button>
                    ))}
                  </div>
                )}
              </div>
              <span className="flex-none tabular-nums text-foreground-muted">{group.items.length}</span>
            </li>
          )
        })}
      </ul>
      <p className="mt-1.5 border-t border-border pt-1.5 text-foreground-muted">
        {check.errors.length ? t("checkBlocks", { proceed: t("proceed") }) : t("checkAdvises")}
      </p>
    </div>
  )
}

export interface ProceedButtonProps {
  check: SpecCheck
  tellChat: NonNullable<DeckPorts["tellChat"]>
  /** The outline has edits not sent. */
  dirty: boolean
  busy: boolean
}

export function ProceedButton({ check, tellChat, dirty, busy }: ProceedButtonProps) {
  const t = useTranslations("deckSurface.outline")
  const notify = useNotice()
  const whyId = useId()
  const why = !check.ok ? t("proceedNeedsCheck") : dirty ? t("proceedNeedsSend") : busy ? t("busyRefused") : null
  const proceed = async () => {
    if (why !== null) return
    try {
      const delivery = await tellChat({ text: t("proceedMessage") })
      notify(delivery === "sent" ? { kind: "success", text: t("sent") } : { kind: "success", text: t("proceedHanded") })
    } catch (error) {
      const reason = error instanceof Error ? error.message : String(error ?? "")
      notify({ kind: "error", text: reason ? t("failure", { what: t("proceedFailed"), reason }) : t("proceedFailed") })
    }
  }
  // The reason is a hidden node outside the button: inside, it would join the button's name.
  return (
    <>
      <button
        type="button"
        onClick={() => void proceed()}
        aria-disabled={why !== null || undefined}
        aria-describedby={why !== null ? whyId : undefined}
        title={why ?? undefined}
        className="inline-flex h-7 flex-none items-center gap-1.5 rounded-md bg-primary px-2.5 text-xs font-medium text-primary-foreground transition-opacity hover:opacity-90 aria-disabled:cursor-default aria-disabled:opacity-40 aria-disabled:hover:opacity-40 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
      >
        <Check className="h-3.5 w-3.5" aria-hidden />
        {t("proceed")}
      </button>
      {why !== null && <span id={whyId} hidden>{why}</span>}
    </>
  )
}
