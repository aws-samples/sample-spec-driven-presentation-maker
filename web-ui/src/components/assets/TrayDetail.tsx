// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
"use client"

/**
 * One file opened in the import dialog (the dialog's content switches; no second dialog): the
 * preview between ‹ › with the nearby files under it, and the name, kind, background, tags and
 * description. Enter in the name moves to the next file (Shift+Enter the previous one), Esc
 * goes back to the list, ← → outside the fields move too. The sequence is the screen order
 * when the file was opened. Mount it with `key={row.id}` so each file starts fresh.
 */

import { useEffect, useRef, useState, type KeyboardEvent, type ReactNode } from "react"
import { useTranslations } from "next-intl"
import { ChevronLeft, ChevronRight } from "lucide-react"
import { cn } from "@/lib/utils"
import type { FixedField, PoolTag, WordValue } from "@/lib/assets/tagMatch"
import type { RulesPayload } from "@/services/assetService"
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip"
import { toggleBackground } from "@/components/assets/AssetBackgroundButtons"
import { backgroundProps, type PreviewBackground } from "@/components/assets/BackgroundToggle"
import { ChoiceButtons } from "@/components/assets/ChoiceButtons"
import { TagField, type TagChip } from "@/components/assets/TagField"
import type { ImportRow } from "@/components/assets/importRow"

const kbd = (chunks: ReactNode) => (
  <kbd className="inline-flex h-[18px] items-center rounded border border-border-hover px-[5px] font-sans text-[11px] leading-none text-foreground-secondary">
    {chunks}
  </kbd>
)

export function TrayDetail({
  row, sequence, rowsById, referenceKey, sameAs, autoTags, pool, kindWords, bgWords, rules,
  onChange, onStep, onJump, onBack, onRemove, onTagAdded,
}: {
  row: ImportRow
  /** The ids walked by Enter and ‹ ›. */
  sequence: readonly string[]
  rowsById: ReadonlyMap<string, ImportRow>
  referenceKey: string
  sameAs?: string
  /** The folder-name tags of this file. */
  autoTags: readonly string[]
  pool: ReadonlyMap<string, PoolTag>
  kindWords: readonly WordValue[]
  bgWords: readonly WordValue[]
  rules: RulesPayload
  onChange: (change: Partial<ImportRow>) => void
  /** Move by `dir`; past the last file goes back to the list. */
  onStep: (dir: 1 | -1) => void
  onJump: (id: string) => void
  onBack: () => void
  onRemove: () => void
  onTagAdded: (tag: string) => void
}) {
  const t = useTranslations("assetAdd.detail")
  const tPage = useTranslations("assetsPage")
  const tMeta = useTranslations("assetMeta")
  const tGrid = useTranslations("assetAdd.grid")
  const [name, setName] = useState(row.displayName)
  const [preview, setPreview] = useState<PreviewBackground>(row.background === "dark" ? "dark" : "light")
  const nameRef = useRef<HTMLInputElement | null>(null)

  useEffect(() => {
    nameRef.current?.focus()
    nameRef.current?.select()
  }, [])

  const index = sequence.indexOf(row.id)
  const near = sequence.slice(Math.max(0, index - 4), index + 5).map((id) => rowsById.get(id)).filter((r): r is ImportRow => !!r)
  const paint = backgroundProps(preview)
  const maxName = rules.maxDisplayNameLength ?? 200

  const commitName = (value: string) => {
    setName(value)
    const next = value.trim().slice(0, maxName) || row.stem
    if (next !== row.displayName) onChange({ displayName: next })
  }
  const setBackground = (value: string) => {
    onChange({ background: value })
    setPreview(value === "dark" ? "dark" : "light")
  }
  const setFixed = (field: FixedField, value: string) => {
    if (field === "kind") onChange({ kind: value })
    else if (!(row.background === value || row.background === "both")) setBackground(toggleBackground(row.background, value as "dark" | "light"))
  }
  const pressed = (field: FixedField, value: string) =>
    field === "kind" ? row.kind === value : row.background === value || row.background === "both"

  const chips: TagChip[] = [
    ...autoTags.map((tag) => ({ tag, auto: true })),
    ...row.ownTags.map((tag) => ({ tag, auto: false })),
  ]

  const onKeyDown = (e: KeyboardEvent<HTMLDivElement>) => {
    const target = e.target as HTMLElement
    if (target.closest("input, textarea")) return
    if (e.key === "ArrowLeft" || e.key === "ArrowRight") {
      e.preventDefault()
      onStep(e.key === "ArrowRight" ? 1 : -1)
    }
  }

  const label = "text-sm text-foreground-muted"
  const arrow = "inline-flex h-12 w-12 items-center justify-center rounded-full border border-border-hover bg-background-raised text-foreground shadow-[var(--shadow-card)] transition-colors hover:enabled:bg-background-hover disabled:opacity-30"

  return (
    <div onKeyDown={onKeyDown} className="grid grid-cols-[minmax(0,1fr)_380px] items-start gap-10 pt-1" data-testid="tray-detail">
      <div className="grid grid-cols-[minmax(0,696px)] justify-center gap-3">
        <div className="flex justify-end px-[60px]">
          <ChoiceButtons
            label={t("previewAria")}
            options={(["light", "dark", "checker"] as const).map((v) => ({ value: v, label: tPage(`bg.${v}`) }))}
            isPressed={(v) => v === preview}
            onPress={(v) => setPreview(v as PreviewBackground)}
            tabbable={false}
          />
        </div>
        <div className="grid grid-cols-[48px_minmax(0,576px)_48px] items-center justify-center gap-3">
          <button type="button" className={arrow} aria-label={t("prev")} disabled={index <= 0} onClick={() => onStep(-1)}>
            <ChevronLeft className="h-[26px] w-[26px]" strokeWidth={1.8} />
          </button>
          <div
            className={cn(
              "relative mx-auto aspect-[4/3] w-full max-w-[576px] overflow-hidden rounded-[18px] transition-colors",
              "after:pointer-events-none after:absolute after:inset-0 after:rounded-[inherit] after:shadow-[inset_0_0_0_1px_var(--border)]",
              paint.className,
            )}
            style={paint.style}
          >
            {row.previewUrl && <img src={row.previewUrl} alt={row.displayName} className="h-full w-full object-contain" />}
          </div>
          <button type="button" className={arrow} aria-label={t("next")} disabled={index >= sequence.length - 1} onClick={() => onStep(1)}>
            <ChevronRight className="h-[26px] w-[26px]" strokeWidth={1.8} />
          </button>
        </div>
        <div className="mt-1 text-center tabular-nums text-foreground-secondary">{t("position", { index: index + 1, total: sequence.length })}</div>
        <div className="flex justify-center gap-2 px-[60px]" aria-label={t("stripAria")}>
          {near.map((r) => {
            const p = backgroundProps(r.background === "dark" ? "dark" : "light")
            return (
              <button
                key={r.id}
                type="button"
                tabIndex={-1}
                title={r.displayName}
                onClick={() => onJump(r.id)}
                className={cn(
                  "relative block h-[42px] w-14 shrink-0 overflow-hidden rounded-md transition-opacity",
                  r.id === row.id ? "opacity-100 outline outline-2 outline-offset-2 outline-foreground" : "opacity-55 hover:opacity-90",
                  p.className,
                )}
                style={p.style}
              >
                {r.previewUrl && <img src={r.previewUrl} alt="" className="h-full w-full object-contain" />}
              </button>
            )
          })}
        </div>
      </div>

      <div className="grid gap-5">
        <div className="grid gap-2">
          <label htmlFor="tray-detail-name" className={label}>{t("name")}</label>
          <input
            id="tray-detail-name"
            ref={nameRef}
            value={name}
            maxLength={maxName}
            autoComplete="off"
            spellCheck={false}
            onChange={(e) => commitName(e.target.value)}
            onKeyDown={(e) => {
              if (e.nativeEvent.isComposing || e.keyCode === 229) return
              if (e.key === "Enter") { e.preventDefault(); onStep(e.shiftKey ? -1 : 1) }
              if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); onBack() }
            }}
            className="h-11 w-full rounded-full border border-input bg-transparent px-4 text-[15px] outline-none focus:border-ring"
          />
          <div className="flex flex-wrap items-center gap-x-1.5 gap-y-1 text-xs text-foreground-muted" data-testid="detail-key">
            <span>{row.fileName}</span><span>·</span><span>{t("key")}</span>
            <span className="truncate font-mono">{referenceKey}</span>
          </div>
          {row.fixedKey && row.fixedKey !== referenceKey && (
            <div className="text-xs text-foreground-muted">{t("staleRef", { ref: row.fixedKey })}</div>
          )}
          {sameAs !== undefined && (
            <div className="text-xs text-foreground-muted">{tGrid("sameContent", { name: sameAs })}</div>
          )}
          <div className="flex flex-wrap items-center gap-x-3.5 gap-y-1.5 text-xs text-foreground-muted">
            {(["keyNext", "keyPrev", "keyTags", "keyList"] as const).map((k) => (
              <span key={k} className="inline-flex items-center gap-1">{t.rich(k, { kbd })}</span>
            ))}
          </div>
        </div>
        <div className="grid gap-2">
          <span id="tray-detail-kind" className={label}>{t("kind")}</span>
          <ChoiceButtons
            label={t("kind")}
            options={rules.kinds.map((v) => ({ value: v, label: tMeta.has(`kinds.${v}`) ? tMeta(`kinds.${v}`) : v }))}
            isPressed={(v) => row.kind === v}
            onPress={(v) => onChange({ kind: row.kind === v ? "" : v })}
            tabbable={false}
          />
        </div>
        <div className="grid gap-2">
          <span className={cn(label, "inline-flex items-center gap-1.5")}>
            {t("background")}
            <Tooltip>
              <TooltipTrigger asChild>
                <button
                  type="button"
                  tabIndex={-1}
                  aria-label={tMeta("backgroundHelp")}
                  className="h-[18px] w-[18px] shrink-0 rounded-full border border-border-hover text-center text-xs leading-4 text-foreground-muted hover:border-foreground-muted hover:text-foreground"
                >
                  ?
                </button>
              </TooltipTrigger>
              <TooltipContent className="max-w-xs">{tMeta("backgroundHelp")}</TooltipContent>
            </Tooltip>
          </span>
          <ChoiceButtons
            label={t("background")}
            options={(["dark", "light"] as const).map((v) => ({ value: v, label: tMeta(`backgrounds.${v}`) }))}
            isPressed={(v) => row.background === v || row.background === "both"}
            onPress={(v) => setBackground(toggleBackground(row.background, v as "dark" | "light"))}
            tabbable={false}
          />
        </div>
        <div className="grid gap-2">
          <label htmlFor="tray-detail-tags" className={label}>{t("tags")}</label>
          <TagField
            id="tray-detail-tags"
            chips={chips}
            placement="inline"
            pool={pool}
            kindWords={kindWords}
            bgWords={bgWords}
            pressed={pressed}
            maxTags={rules.maxTags}
            maxTagLength={rules.maxTagLength}
            onAdd={(tag) => { onChange({ ownTags: [...row.ownTags, tag], droppedAuto: row.droppedAuto.filter((d) => d !== tag) }); onTagAdded(tag) }}
            onRemove={(chip) => onChange(chip.auto
              ? { droppedAuto: [...row.droppedAuto, chip.tag] }
              : { ownTags: row.ownTags.filter((tag) => tag !== chip.tag) })}
            onRemoveLast={() => { if (row.ownTags.length) onChange({ ownTags: row.ownTags.slice(0, -1) }) }}
            onFixed={setFixed}
            onEscape={onBack}
            onEnterEmpty={(shift) => onStep(shift ? -1 : 1)}
          />
        </div>
        <div className="grid gap-2">
          <label htmlFor="tray-detail-description" className={label}>{t("description")}</label>
          <textarea
            id="tray-detail-description"
            rows={3}
            value={row.description}
            maxLength={rules.maxDescriptionLength}
            placeholder={t("descriptionPlaceholder")}
            onChange={(e) => onChange({ description: e.target.value })}
            onKeyDown={(e) => { if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); onBack() } }}
            className="w-full resize-y rounded-2xl border border-input bg-transparent px-3 py-2 text-sm outline-none placeholder:text-foreground-muted focus:border-ring"
          />
        </div>
        <button
          type="button"
          onClick={onRemove}
          className="justify-self-start whitespace-nowrap text-sm text-foreground-muted underline decoration-border-hover underline-offset-[3px] hover:text-foreground hover:decoration-current"
        >
          {t("remove")}
        </button>
      </div>
    </div>
  )
}
