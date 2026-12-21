// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * Menu — a button that opens a short list of choices (the PPTX download with or without notes).
 *
 * The list is a popover (the Popover API: the top layer, light dismiss) with `role="menu"`.
 * When it opens, its first item has the focus; ↑ and ↓ move it, Enter or a click chooses, and
 * Esc closes the list and puts the focus back on the button. It sits under the button's right
 * edge, inside the window.
 */

"use client"

import { useEffect, useId, useRef, useState, type ReactNode } from "react"

export interface MenuItem {
  id: string
  label: string
  enabled: boolean
  run(): void
}

interface MenuProps {
  /** What the button shows (an icon and a word). */
  children: ReactNode
  /** The button's name. */
  label: string
  title?: string
  items: readonly MenuItem[]
  className?: string
}

const GAP_PX = 4

export function Menu({ children, label, title, items, className }: MenuProps) {
  const id = useId()
  const button = useRef<HTMLButtonElement>(null)
  const list = useRef<HTMLDivElement>(null)
  const [open, setOpen] = useState(false)

  useEffect(() => {
    const el = list.current
    if (!el) return
    const onToggle = (event: Event) => {
      const shown = (event as ToggleEvent).newState === "open"
      setOpen(shown)
      if (!shown) return
      const anchor = button.current?.getBoundingClientRect()
      if (anchor) {
        el.style.top = `${anchor.bottom + GAP_PX}px`
        el.style.right = `${Math.max(GAP_PX, document.documentElement.clientWidth - anchor.right)}px`
      }
      el.querySelector<HTMLElement>('[role="menuitem"]:not([aria-disabled="true"])')?.focus()
    }
    el.addEventListener("toggle", onToggle)
    return () => el.removeEventListener("toggle", onToggle)
  }, [])

  const close = (refocus: boolean) => {
    try {
      list.current?.hidePopover?.()
    } catch {
      // Already closed (Esc closes the popover by itself).
    }
    if (refocus) button.current?.focus()
  }

  const onKeyDown = (event: React.KeyboardEvent) => {
    const entries = [...(list.current?.querySelectorAll<HTMLElement>('[role="menuitem"]') ?? [])]
    const at = entries.indexOf(document.activeElement as HTMLElement)
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault()
      const step = event.key === "ArrowDown" ? 1 : -1
      entries[(at + step + entries.length) % entries.length]?.focus()
    } else if (event.key === "Escape") {
      event.preventDefault()
      close(true)
    }
  }

  return (
    <>
      <button
        ref={button}
        type="button"
        popoverTarget={id}
        aria-haspopup="menu"
        aria-expanded={open}
        aria-controls={id}
        aria-label={label}
        title={title}
        className={className}
      >
        {children}
      </button>
      <div
        ref={list}
        id={id}
        popover="auto"
        role="menu"
        aria-label={label}
        onKeyDown={onKeyDown}
        className="fixed left-auto m-0 min-w-48 rounded-lg border border-border-hover bg-popover p-1 text-popover-foreground shadow-[var(--shadow-float)]"
      >
        {items.map((item) => (
          <button
            key={item.id}
            type="button"
            role="menuitem"
            aria-disabled={!item.enabled || undefined}
            tabIndex={-1}
            onClick={() => {
              if (!item.enabled) return
              close(true)
              item.run()
            }}
            className="flex w-full items-center rounded-md px-2.5 py-1.5 text-left text-sm outline-none transition-colors hover:bg-background-hover focus-visible:bg-background-hover aria-disabled:cursor-default aria-disabled:opacity-40 aria-disabled:hover:bg-transparent"
          >
            {item.label}
          </button>
        ))}
      </div>
    </>
  )
}
