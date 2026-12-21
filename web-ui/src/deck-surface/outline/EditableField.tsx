// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * A field of the outline: typing writes through `onChange` at once, and the whole typing is
 * one history step, from the moment the field is entered (`snapshot`) to the moment it is
 * left (`commit`). Esc puts back what was there and leaves; Enter leaves a one-line field
 * (⌘Enter a multi-line one). Enter during an IME conversion is not a key of the field's.
 *
 * Keys the field uses are marked `preventDefault`, so the panel's own listener leaves them.
 */

"use client"

import { useEffect, useRef, useState } from "react"
import type { KeyboardEvent as ReactKeyboardEvent } from "react"
import { AutosizeTextarea } from "@/deck-surface/ui/AutosizeTextarea"
import { useCompositionSafe } from "@/deck-surface/ui/useCompositionSafe"
import { useOutline } from "./store"
import type { OutlineDocument } from "./outlineDocument"

export type FieldDone = "enter" | "escape" | "blur"

export interface EditableFieldProps {
  value: string
  onChange(value: string): void
  /** The field's accessible name. */
  label: string
  name: string
  placeholder?: string
  multiline?: boolean
  className?: string
  /** Take focus when drawn. */
  autoFocus?: boolean
  /** Rows shown while the field is not being edited (folded); all of them while it is. */
  maxRows?: number
  onDone?(how: FieldDone): void
}

export function EditableField({
  value, onChange, label, name, placeholder, multiline = false, className = "", autoFocus = false, maxRows, onDone,
}: EditableFieldProps) {
  const outline = useOutline()
  const { onCompositionStart, onCompositionEnd, getIsComposing } = useCompositionSafe()
  const ref = useRef<HTMLTextAreaElement | null>(null)
  const before = useRef<{ doc: OutlineDocument; value: string } | null>(null)
  const done = useRef<FieldDone | null>(null)
  const [focused, setFocused] = useState(false)
  const [draft, setDraft] = useState(value)
  const shown = focused ? draft : value

  useEffect(() => {
    if (!autoFocus) return
    const field = ref.current
    if (!field) return
    field.focus({ preventScroll: true })
    field.setSelectionRange(field.value.length, field.value.length)
    field.scrollIntoView?.({ block: "nearest" })
  }, [autoFocus])

  const leave = (how: FieldDone) => {
    done.current = how
    ref.current?.blur()
  }

  const onKeyDown = (event: ReactKeyboardEvent<HTMLTextAreaElement>) => {
    if (getIsComposing(event)) return
    if (event.key === "Escape") {
      event.preventDefault()
      const held = before.current
      if (held && outline) outline.restore(held.doc)
      if (held) setDraft(held.value)
      before.current = null
      leave("escape")
      return
    }
    if (event.key === "Enter" && (!multiline || event.metaKey || event.ctrlKey)) {
      event.preventDefault()
      leave("enter")
    }
  }

  return (
    <AutosizeTextarea
      ref={ref}
      name={name}
      aria-label={label}
      placeholder={placeholder}
      value={shown}
      rows={1}
      maxRows={focused ? undefined : maxRows}
      spellCheck
      className={`block w-full resize-none rounded-md bg-transparent outline-none transition-colors placeholder:text-foreground-muted hover:bg-background-hover focus:bg-background focus:ring-1 focus:ring-ring ${className}`}
      onFocus={() => {
        setFocused(true)
        setDraft(value)
        done.current = null
        before.current = outline ? { doc: outline.snapshot(), value } : null
      }}
      onChange={(event) => {
        const next = multiline ? event.target.value : event.target.value.replace(/\r?\n/g, " ")
        setDraft(next)
        onChange(next)
      }}
      onBlur={() => {
        setFocused(false)
        const held = before.current
        before.current = null
        if (held && outline) outline.commit(held.doc)
        onDone?.(done.current ?? "blur")
        done.current = null
      }}
      onKeyDown={onKeyDown}
      onCompositionStart={onCompositionStart}
      onCompositionEnd={onCompositionEnd}
    />
  )
}
