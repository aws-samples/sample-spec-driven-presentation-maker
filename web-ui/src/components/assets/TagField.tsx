// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
"use client"

/**
 * The tag field of the import dialog (the opened file and the selection bar): chips, an input
 * and, while it has focus, the suggestions as chips in lines (one line per group, the group's
 * name at the left). Typing a kind or background word puts one "set the kind to …" chip on a
 * line of its own at the start; it presses the buttons instead of adding a tag.
 *
 * Keys: ↑ ↓ move between lines (keeping the horizontal position), ← → within a line once a
 * chip was reached with ↑ / ↓, Enter takes the current chip or the typed word, Esc closes the
 * suggestions and, on an empty field, does what Esc does around the field (`onEscape`).
 * Nothing happens while an IME is composing.
 */

import { useId, useMemo, useRef, useState, type CSSProperties, type KeyboardEvent } from "react"
import { useTranslations } from "next-intl"
import { Brush, Image as ImageIcon, Moon, Plus, Shapes, Stamp, Sun, Workflow, X } from "lucide-react"
import { cn } from "@/lib/utils"
import {
  normTag, resolveTag, suggest, wordOf, type FixedField, type PoolTag, type WordValue,
} from "@/lib/assets/tagMatch"

export interface TagChip {
  tag: string
  /** From a folder name (dashed). */
  auto: boolean
}

const FIXED_ICONS: Record<string, typeof Plus> = {
  icon: Shapes, logo: Stamp, photo: ImageIcon, illustration: Brush, diagram: Workflow, dark: Moon, light: Sun,
}

type Option =
  | { kind: "fixed"; field: FixedField; value: string }
  | { kind: "tag"; tag: string; count: number }
  | { kind: "add"; text: string }

/** The typed prefix in bold, matched with the same normalising (ぶら marks ブラ in ブランド). */
function emphasis(text: string, nq: string) {
  if (nq) {
    for (let k = 1; k <= text.length; k++) {
      if (normTag(text.slice(0, k)) === nq) return <><b className="font-bold">{text.slice(0, k)}</b>{text.slice(k)}</>
    }
  }
  return text
}

export function TagField({
  id, chips, onAdd, onRemove, onRemoveLast, onFixed, pool, kindWords, bgWords, pressed,
  maxTags, maxTagLength, placement, onEscape, onEnterEmpty, ariaLabel, autoFocus,
}: {
  id: string
  chips: readonly TagChip[]
  onAdd: (tag: string) => void
  onRemove: (chip: TagChip) => void
  /** Backspace on an empty field. */
  onRemoveLast?: () => void
  onFixed: (field: FixedField, value: string) => void
  pool: ReadonlyMap<string, PoolTag>
  kindWords: readonly WordValue[]
  bgWords: readonly WordValue[]
  pressed: (field: FixedField, value: string) => boolean
  maxTags: number
  maxTagLength: number
  /** inline: the suggestions push what is below down; panel: inside the bar's floating panel. */
  placement: "inline" | "panel"
  /** Esc that the field does not use itself. */
  onEscape?: () => void
  /** Enter on an empty field without a current chip. */
  onEnterEmpty?: (shift: boolean) => void
  ariaLabel?: string
  autoFocus?: boolean
}) {
  const t = useTranslations("assetAdd.tags")
  const tMeta = useTranslations("assetMeta")
  const listId = useId()
  const [query, setQuery] = useState("")
  const [focused, setFocused] = useState(false)
  const [closed, setClosed] = useState(false)
  const [hi, setHi] = useState(-1)
  const [navigated, setNavigated] = useState(false)
  const box = useRef<HTMLDivElement | null>(null)

  const result = useMemo(
    () => suggest({ query, pool, have: chips.map((c) => c.tag), kindWords, bgWords, pressed }),
    [query, pool, chips, kindWords, bgWords, pressed],
  )
  const lines: Option[][] = useMemo(() => {
    const out: Option[][] = []
    if (result.fixed) out.push([{ kind: "fixed", ...result.fixed }])
    const tags: Option[] = result.tags.map((tag) => ({ kind: "tag", ...tag }))
    if (result.add) tags.push({ kind: "add", text: result.add })
    if (tags.length) out.push(tags)
    return out
  }, [result])
  const flat = lines.flat()
  const shown = focused && !closed && flat.length > 0
  const current = shown && hi >= 0 && hi < flat.length ? hi : -1
  const nq = normTag(query)

  const clear = () => {
    setQuery("")
    setHi(-1)
    setNavigated(false)
  }
  const addTag = (raw: string) => {
    const tag = resolveTag(raw, pool).slice(0, maxTagLength).trim()
    if (!tag) return
    if (chips.length < maxTags && !chips.some((c) => normTag(c.tag) === normTag(tag))) onAdd(tag)
    clear()
  }
  const take = (option: Option) => {
    if (option.kind === "fixed") {
      onFixed(option.field, option.value)
      clear()
    } else {
      addTag(option.kind === "tag" ? option.tag : option.text)
    }
  }

  const options = () => Array.from(box.current?.querySelectorAll<HTMLElement>("[data-line]") ?? [])
  /** ↑ ↓ between lines (round), the chip nearest in x on the nearest row; ← → within a line. */
  const move = (key: string) => {
    if (flat.length === 0) return
    const els = options()
    const lineOf = (i: number) => Number(els[i]?.dataset.line ?? 0)
    const inLine = (l: number) => flat.map((_, i) => i).filter((i) => lineOf(i) === l)
    if (key === "ArrowLeft" || key === "ArrowRight") {
      if (current < 0) return
      const same = inLine(lineOf(current))
      const at = same.indexOf(current) + (key === "ArrowRight" ? 1 : -1)
      setHi(same[Math.max(0, Math.min(same.length - 1, at))])
      return
    }
    const down = key === "ArrowDown"
    if (current < 0) {
      setHi(inLine(down ? 0 : lines.length - 1)[0])
      return
    }
    const target = inLine((lineOf(current) + (down ? 1 : -1) + lines.length) % lines.length)
    const rect = (i: number) => els[i]?.getBoundingClientRect()
    const tops = target.map((i) => Math.round(rect(i)?.top ?? 0))
    const row = down ? Math.min(...tops) : Math.max(...tops)
    const here = rect(current)
    const x = here ? here.left + here.width / 2 : 0
    const dist = (i: number) => {
      const r = rect(i)
      return r ? Math.abs(r.left + r.width / 2 - x) : 0
    }
    const candidates = target.filter((_, k) => tops[k] === row)
    setHi(candidates.reduce((best, i) => (dist(i) < dist(best) ? i : best), candidates[0]))
  }

  const onKeyDown = (e: KeyboardEvent<HTMLInputElement>) => {
    if (e.nativeEvent.isComposing || e.keyCode === 229) return
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault()
      if (closed) {
        setClosed(false)
        setHi(-1)
        setNavigated(true)
        return
      }
      setNavigated(true)
      move(e.key)
      return
    }
    if ((e.key === "ArrowLeft" || e.key === "ArrowRight") && !e.shiftKey && navigated && current >= 0) {
      e.preventDefault()
      move(e.key)
      return
    }
    if (e.key === "Escape") {
      if (shown && query.trim()) {
        e.preventDefault()
        e.stopPropagation()
        setClosed(true)
        setHi(-1)
        return
      }
      if (onEscape) {
        e.preventDefault()
        e.stopPropagation()
        setClosed(true)
        onEscape()
      }
      return
    }
    if (e.key === "Enter") {
      e.preventDefault()
      if (current >= 0) return take(flat[current])
      const text = query.trim()
      if (!text) return onEnterEmpty?.(e.shiftKey)
      const word = wordOf(text, kindWords, bgWords)
      if (word) {
        onFixed(word.field, word.value)
        clear()
      } else {
        addTag(text)
      }
      return
    }
    if (e.key === "Backspace" && !query && onRemoveLast) {
      e.preventDefault()
      onRemoveLast()
    }
  }

  const fixedLabel = (field: FixedField, value: string) => {
    const name = field === "kind"
      ? (tMeta.has(`kinds.${value}`) ? tMeta(`kinds.${value}`) : value)
      : tMeta(`backgrounds.${value}`)
    return field === "kind" ? t("setKind", { value: name }) : t("setBackground", { value: name })
  }

  let index = 0
  const renderOption = (option: Option, line: number) => {
    const k = index++
    const isCurrent = k === current
    const base = "inline-flex h-7 max-w-full items-center gap-[5px] whitespace-nowrap rounded-full border px-2.5 text-xs text-foreground"
    const surface = placement === "panel" ? "var(--popover)" : "var(--background)"
    let body
    let cls: string
    let style: CSSProperties | undefined
    if (option.kind === "fixed") {
      const Icon = FIXED_ICONS[option.value] ?? Shapes
      cls = cn(base, "border-transparent pl-2", isCurrent && "border-foreground-secondary")
      style = { background: `color-mix(in oklab, var(--foreground) ${isCurrent ? 16 : 10}%, ${surface})` }
      body = <><Icon className="h-3 w-3 shrink-0 text-foreground-secondary" strokeWidth={2} /><span className="min-w-0 truncate">{fixedLabel(option.field, option.value)}</span></>
    } else if (option.kind === "tag") {
      cls = cn(base, isCurrent ? "border-foreground-secondary" : "border-border-hover")
      style = isCurrent ? { background: `color-mix(in oklab, var(--foreground) 8%, ${surface})` } : undefined
      body = <><span className="min-w-0 truncate">{emphasis(option.tag, nq)}</span><span className="tabular-nums text-foreground-muted">{option.count}</span></>
    } else {
      cls = cn(base, "pl-1.5 text-foreground-secondary", isCurrent ? "border-foreground-secondary text-foreground" : "border-transparent")
      style = isCurrent ? { background: `color-mix(in oklab, var(--foreground) 8%, ${surface})` } : undefined
      body = <><Plus className="h-3.5 w-3.5 shrink-0" strokeWidth={2} /><span className="min-w-0 truncate">{t.rich("addAs", { text: option.text, b: (c) => <b className="font-bold">{c}</b> })}</span></>
    }
    return (
      <button
        key={k}
        type="button"
        role="option"
        id={`${id}-opt-${k}`}
        aria-selected={isCurrent}
        tabIndex={-1}
        data-line={line}
        className={cls}
        style={style}
        onMouseEnter={() => setHi(k)}
        onClick={() => take(option)}
      >
        {body}
      </button>
    )
  }

  return (
    <div className="flex flex-col">
      <div
        className={cn(
          "flex min-h-8 flex-wrap items-center gap-1.5",
          placement === "inline"
            ? "rounded-[18px] border border-input px-1.5 py-[3px] focus-within:border-ring"
            : "min-w-[320px] px-1",
        )}
      >
        {chips.map((chip) => (
          <span
            key={`${chip.auto ? "auto" : "own"}:${chip.tag}`}
            title={chip.auto ? t("fromFolder") : undefined}
            className={cn(
              "inline-flex h-[26px] items-center gap-0.5 whitespace-nowrap rounded-full border border-border-hover pl-2.5 pr-1 text-xs",
              chip.auto ? "border-dashed text-foreground-secondary" : "text-foreground",
            )}
          >
            {chip.tag}
            <button
              type="button"
              tabIndex={-1}
              onClick={() => onRemove(chip)}
              aria-label={t("removeAria", { tag: chip.tag })}
              className="inline-flex h-[18px] w-[18px] items-center justify-center rounded-full text-foreground-muted hover:text-foreground"
            >
              <X className="h-3 w-3" strokeWidth={2.2} />
            </button>
          </span>
        ))}
        <input
          id={id}
          value={query}
          autoFocus={autoFocus}
          maxLength={maxTagLength}
          autoComplete="off"
          spellCheck={false}
          placeholder={t("placeholder")}
          aria-label={ariaLabel}
          role="combobox"
          aria-expanded={shown}
          aria-controls={listId}
          aria-activedescendant={current >= 0 ? `${id}-opt-${current}` : undefined}
          onFocus={() => { setFocused(true); setClosed(false) }}
          onBlur={() => { setFocused(false); setHi(-1); setNavigated(false) }}
          onMouseDown={() => { if (closed) setClosed(false) }}
          onChange={(e) => {
            setQuery(e.target.value)
            setClosed(false)
            setNavigated(false)
            setHi(e.target.value.trim() ? 0 : -1)
          }}
          onCompositionEnd={(e) => setHi(e.currentTarget.value.trim() ? 0 : -1)}
          onKeyDown={onKeyDown}
          className="h-7 min-w-[180px] flex-1 border-0 bg-transparent px-1 text-sm outline-none placeholder:text-foreground-muted"
        />
      </div>
      <div
        ref={box}
        id={listId}
        role="listbox"
        aria-label={t("suggestionsAria")}
        onMouseDown={(e) => e.preventDefault()}
        className={cn(
          !shown && "hidden",
          "grid gap-2",
          placement === "inline" ? "pt-2" : "mt-2 max-h-[330px] overflow-y-auto overscroll-contain border-t border-border px-1 pb-0.5 pt-2.5",
        )}
      >
        {shown && lines.map((line, l) => {
          const fixedLine = line[0]?.kind === "fixed"
          return (
            <div key={l} role="group" aria-label={fixedLine ? undefined : t("group")} className="grid grid-cols-[28px_minmax(0,1fr)] items-start gap-x-2.5">
              <div className="flex h-7 items-center whitespace-nowrap text-xs text-foreground-muted">{fixedLine ? "" : t("group")}</div>
              <div className="flex min-w-0 flex-wrap items-center gap-1.5">{line.map((o) => renderOption(o, l))}</div>
            </div>
          )
        })}
      </div>
    </div>
  )
}
