// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * useSlashPicker — State and keyboard handling for the chat input slash picker.
 */

"use client"

import { useCallback, useEffect, useMemo, useRef, useState } from "react"
import type { KeyboardEvent, RefObject } from "react"
import { galleryColumns, gridMove, runSizes, slashPanelWidth } from "@/lib/gridNav"
import { isLongText } from "@/lib/longText"
import { buildToken, detectSlashFragment, extractTokens, filterItems, splitQuery, type PickerItem, type PickerKind } from "@/lib/slashToken"

interface UseSlashPickerArgs {
  textareaRef: RefObject<HTMLTextAreaElement | null>
  value: string
  setValue: (next: string) => void
  items: PickerItem[]
  onInserted?: () => void
  /** A long prompt preset's body (its tokens removed), to attach as a snippet labelled with its title. */
  onPromptSnippet?: (snippet: { label: string; text: string }) => void
}

interface UseSlashPickerResult {
  open: boolean
  query: string
  filtered: PickerItem[]
  activeIndex: number
  setActiveIndex: (index: number) => void
  onInputChange: (value: string, caret: number) => void
  onSelectionChange: () => void
  onKeyDown: (event: KeyboardEvent<HTMLTextAreaElement>, isComposing: boolean) => boolean
  select: (item: PickerItem) => void
  /** Narrow to one kind (null: all) by rewriting the `/` fragment, e.g. `/sty` → `/style sty`. */
  setKind: (kind: PickerKind | null) => void
  close: () => void
}

interface ActiveFragment {
  start: number
  query: string
  caret: number
}

export function useSlashPicker({
  textareaRef,
  value,
  setValue,
  items,
  onInserted,
  onPromptSnippet,
}: UseSlashPickerArgs): UseSlashPickerResult {
  const [open, setOpen] = useState(false)
  const [query, setQuery] = useState("")
  const [activeIndex, setActiveIndex] = useState(0)
  const fragmentRef = useRef<ActiveFragment | null>(null)
  const knownStartRef = useRef<number | null>(null)
  const dismissedStartRef = useRef<number | null>(null)
  const queryRef = useRef("")

  const filtered = useMemo(() => filterItems(items, query), [items, query])

  useEffect(() => {
    setActiveIndex((current) => {
      if (filtered.length === 0) return 0
      return Math.min(current, filtered.length - 1)
    })
  }, [filtered.length])

  const close = useCallback(() => {
    setOpen(false)
  }, [])

  const onInputChange = useCallback((nextValue: string, caret: number) => {
    const knownStart = knownStartRef.current
    if (knownStart !== null && nextValue[knownStart] !== "/") {
      knownStartRef.current = null
      dismissedStartRef.current = null
    }

    const fragment = detectSlashFragment(nextValue, caret)
    if (!fragment) {
      fragmentRef.current = null
      setOpen(false)
      return
    }

    fragmentRef.current = { ...fragment, caret }
    if (queryRef.current !== fragment.query) {
      queryRef.current = fragment.query
      setQuery(fragment.query)
      setActiveIndex(0)
    }

    if (fragment.start !== knownStartRef.current) {
      knownStartRef.current = fragment.start
      dismissedStartRef.current = null
      setOpen(true)
    } else if (dismissedStartRef.current !== fragment.start) {
      setOpen(true)
    }
  }, [])

  const onSelectionChange = useCallback(() => {
    const textarea = textareaRef.current
    if (!textarea) {
      setOpen(false)
      return
    }

    const caret = textarea.selectionStart
    const fragment = detectSlashFragment(value, caret)
    if (!fragment || fragment.start !== knownStartRef.current) {
      fragmentRef.current = null
      setOpen(false)
      return
    }

    fragmentRef.current = { ...fragment, caret }
  }, [textareaRef, value])

  const select = useCallback((item: PickerItem) => {
    const textarea = textareaRef.current
    const caret = textarea?.selectionStart ?? fragmentRef.current?.caret
    if (caret == null) return

    const fragment = detectSlashFragment(value, caret)
    if (!fragment) {
      setOpen(false)
      return
    }

    // A prompt acts like pasting its body: a long one becomes a snippet, its tokens stay in the input.
    let insert: string
    if (item.kind === "prompt") {
      const body = item.body ?? ""
      if (onPromptSnippet && isLongText(body)) {
        const { tokens, rest } = extractTokens(body)
        insert = tokens
        if (rest) onPromptSnippet({ label: item.name, text: rest })
      } else {
        insert = body
      }
    } else {
      insert = buildToken({ kind: item.kind, name: item.name })
    }
    const nextValue = value.slice(0, fragment.start) + insert + value.slice(caret)
    const nextCaret = fragment.start + insert.length

    fragmentRef.current = null
    knownStartRef.current = null
    dismissedStartRef.current = null
    queryRef.current = ""
    setQuery("")
    setActiveIndex(0)
    setOpen(false)
    setValue(nextValue)
    onInserted?.()

    requestAnimationFrame(() => {
      textarea?.focus()
      textarea?.setSelectionRange(nextCaret, nextCaret)
    })
  }, [onInserted, onPromptSnippet, setValue, textareaRef, value])

  const setKind = useCallback((kind: PickerKind | null) => {
    const fragment = fragmentRef.current
    if (!fragment) return
    const { term } = splitQuery(fragment.query)
    const nextQuery = kind ? `${kind} ${term}` : term
    const nextValue = value.slice(0, fragment.start + 1) + nextQuery + value.slice(fragment.caret)
    const nextCaret = fragment.start + 1 + nextQuery.length
    setValue(nextValue)
    onInputChange(nextValue, nextCaret)
    const textarea = textareaRef.current
    requestAnimationFrame(() => {
      textarea?.focus()
      textarea?.setSelectionRange(nextCaret, nextCaret)
    })
  }, [onInputChange, setValue, textareaRef, value])

  const onKeyDown = useCallback((event: KeyboardEvent<HTMLTextAreaElement>, isComposing: boolean): boolean => {
    if (isComposing || !open) return false

    // The candidates are a gallery: arrows move through its rows and sections.
    const cols = galleryColumns(slashPanelWidth(window.innerWidth))
    const next = filtered.length > 0 ? gridMove(runSizes(filtered, (item) => item.kind), activeIndex, event.key, cols) : null
    if (next !== null) {
      event.preventDefault()
      setActiveIndex(next)
      return true
    }

    switch (event.key) {
      case "Enter":
      case "Tab": {
        event.preventDefault()
        const item = filtered[activeIndex]
        if (item) select(item)
        return true
      }
      case "Escape":
        event.preventDefault()
        dismissedStartRef.current = fragmentRef.current?.start ?? knownStartRef.current
        close()
        return true
      default:
        return false
    }
  }, [activeIndex, close, filtered, open, select])

  return {
    open,
    query,
    filtered,
    activeIndex,
    setActiveIndex,
    onInputChange,
    onSelectionChange,
    onKeyDown,
    select,
    setKind,
    close,
  }
}
