// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * The header's fit: what gives way when its one row cannot hold everything. First the deck's
 * location (it shrinks by itself, the name does not); then the tabs' words: the header
 * carries `data-tab-words="hidden"` and the tabs are their icons (each keeps its name); then
 * the tabs' marks (the check marks and the slide count): `data-tab-marks="hidden"`, kept only
 * when hiding them is what makes the row hold (each tab is still read out with them); then
 * the deck's name: `data-title-fit="cut"` lets it shrink to an ellipsis. The row does not
 * hold with the controls under the tabs, the row running past its box, or the name wider
 * than the room its group has. It is laid out and looked at rather than read off a width,
 * because the words are as wide as the reader's font and language draw them.
 *
 * Where the row wraps by design (480 px of the surface and narrower) only the marks are
 * measured: the words are hidden there by the stylesheet, and the marks give way when that
 * keeps the controls beside the tabs (where it does not, the row wraps anyway and the marks
 * stay). The attributes are written on the header's node directly, not through React state,
 * so the measuring never renders again.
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
  /** The title group's content width and box, when the deck is named in the row. */
  title?: { scrollWidth: number; clientWidth: number }
}

/** Whether the row holds as laid out: the controls beside the tabs, nothing past the row's box. */
export function headerFits(m: HeaderMeasure): boolean {
  const under = m.controlsTop >= m.tabsBottom - 4
  const named = !m.title || m.title.scrollWidth <= m.title.clientWidth + 0.5
  return !under && m.scrollWidth <= m.clientWidth && named
}

/** The header's parts the fit looks at. */
export interface HeaderParts {
  row: RefObject<HTMLElement | null>
  controls: RefObject<HTMLElement | null>
  /** The group holding the deck's name and location (absent before the deck is read). */
  title: RefObject<HTMLElement | null>
}

function measure(row: HTMLElement, tabs: HTMLElement, controls: HTMLElement, title: HTMLElement | null): HeaderMeasure {
  const t = tabs.getBoundingClientRect()
  return {
    tabsTop: t.top,
    tabsBottom: t.bottom,
    controlsTop: controls.getBoundingClientRect().top,
    scrollWidth: row.scrollWidth,
    clientWidth: row.clientWidth,
    title: title ? { scrollWidth: title.scrollWidth, clientWidth: title.clientWidth } : undefined,
  }
}

function fit(row: HTMLElement, controls: HTMLElement, title: HTMLElement | null) {
  delete row.dataset.tabWords
  delete row.dataset.tabMarks
  delete row.dataset.titleFit
  const tabs = row.querySelector<HTMLElement>('[role="tablist"]')
  if (!tabs || tabs.getBoundingClientRect().height === 0) return // not laid out (hidden, or no layout at all)
  const fits = () => headerFits(measure(row, tabs, controls, title))
  const wraps = getComputedStyle(row).flexWrap === "wrap"
  if (fits()) return
  if (!wraps) {
    row.dataset.tabWords = "hidden"
    if (fits()) return
  }
  row.dataset.tabMarks = "hidden"
  if (fits()) return
  delete row.dataset.tabMarks
  if (!wraps && title) row.dataset.titleFit = "cut"
}

/**
 * Keeps the header's row fitted: once laid out, whenever `key` changes (the words' language,
 * the deck's name or location, the tabs' marks: hidden words, hidden marks and a cut name
 * change no size), and whenever the
 * row, its tablist or its controls block change size.
 */
export function useHeaderFit({ row, controls, title }: HeaderParts, key: string) {
  useLayoutEffect(() => {
    if (row.current && controls.current) fit(row.current, controls.current, title.current)
  }, [row, controls, title, key])

  useEffect(() => {
    const el = row.current, block = controls.current
    if (!el || !block || typeof ResizeObserver === "undefined") return
    const observer = new ResizeObserver(() => fit(el, block, title.current))
    observer.observe(el)
    observer.observe(block)
    const tabs = el.querySelector('[role="tablist"]')
    if (tabs) observer.observe(tabs)
    return () => observer.disconnect()
  }, [row, controls, title])
}
