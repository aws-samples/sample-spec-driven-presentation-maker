// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * The header's fit: whether its one row holds the tabs with their words. The row is laid out
 * with the words and looked at; with the controls under the tabs, or the row running past its
 * box, the header carries `data-tab-words="hidden"` and the tabs are their icons (each keeps
 * its name). Measured rather than read off a width, because the words are as wide as the
 * reader's font and language draw them.
 *
 * Where the row wraps by design (480 px of the surface and narrower) nothing is measured: the
 * words are hidden there by the stylesheet. The attribute is written on the header's node
 * directly, not through React state, so the measuring never renders again.
 */

import { useEffect, useLayoutEffect, type RefObject } from "react"

/** What the fit is decided from, in px (page boxes and the row's own widths). */
export interface HeaderMeasure {
  tabsTop: number
  tabsBottom: number
  controlsTop: number
  /** The row's content width (`scrollWidth`) and its box (`clientWidth`). */
  scrollWidth: number
  clientWidth: number
}

/** Whether the row holds as laid out: the controls beside the tabs, nothing past the row's box. */
export function headerFits(m: HeaderMeasure): boolean {
  const under = m.controlsTop >= m.tabsBottom - 4
  return !under && m.scrollWidth <= m.clientWidth
}

const TAB_WORDS = "tabWords"

function fit(row: HTMLElement, controls: HTMLElement) {
  delete row.dataset[TAB_WORDS]
  if (getComputedStyle(row).flexWrap === "wrap") return
  const tabs = row.querySelector<HTMLElement>('[role="tablist"]')
  if (!tabs) return
  const t = tabs.getBoundingClientRect()
  if (t.height === 0) return // not laid out (hidden, or no layout at all)
  const fits = headerFits({
    tabsTop: t.top,
    tabsBottom: t.bottom,
    controlsTop: controls.getBoundingClientRect().top,
    scrollWidth: row.scrollWidth,
    clientWidth: row.clientWidth,
  })
  if (!fits) row.dataset[TAB_WORDS] = "hidden"
}

/**
 * Keeps the header `row` fitted: once laid out, whenever `key` changes (the words' language,
 * the deck's name or location: hidden words change no size), and whenever the row, its
 * tablist or its `controls` block change size.
 */
export function useHeaderFit(row: RefObject<HTMLElement | null>, controls: RefObject<HTMLElement | null>, key: string) {
  useLayoutEffect(() => {
    if (row.current && controls.current) fit(row.current, controls.current)
  }, [row, controls, key])

  useEffect(() => {
    const el = row.current, block = controls.current
    if (!el || !block || typeof ResizeObserver === "undefined") return
    const observer = new ResizeObserver(() => fit(el, block))
    observer.observe(el)
    observer.observe(block)
    const tabs = el.querySelector('[role="tablist"]')
    if (tabs) observer.observe(tabs)
    return () => observer.disconnect()
  }, [row, controls])
}
