// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * The view's own controls, at the right end of the surface's header: reload the deck, the
 * settings (language and colour theme), fold the view away, full screen. They are drawn as the
 * style gallery's (views/base.css `button.icon-only`, `.quiet`, `#settings-panel`), with the icons the server puts into the
 * document (icons.svg). The fold and full-screen buttons belong to bridge.js's helpers, which
 * write their click, `hidden` and `aria-expanded`; React gives them only a node (host.bindFold,
 * host.bindFullScreen) and draws the icon and the name the helpers say.
 */

import { useCallback, useEffect, useId, useLayoutEffect, useRef, useState } from "react"
import { useTranslations } from "next-intl"
import type { Host, LanguageChoice, ThemeChoice } from "./host"

/** The icons this file draws, each a `<symbol id>` of sdpm/sdpm/tools/apps/views/icons.svg. */
export const CHROME_ICONS = ["i-refresh", "i-settings", "i-chev-up", "i-chev-down", "i-expand", "i-shrink"] as const
type Icon = (typeof CHROME_ICONS)[number]

/** How close the settings panel may come to the view's edge, in px (bridge.js PANEL_EDGE). */
const PANEL_EDGE = 8

/* The gallery's `button.icon-only` (views/base.css): 12 px on a line of 1, no border, the
   host's small radius, a pointer. Reload, settings and fold are also `quiet` (muted words);
   full screen is not, so it takes the foreground colour. */
const BUTTON =
  "inline-flex flex-none cursor-pointer items-center justify-center border-none p-1.5 text-xs leading-none " +
  "rounded-[var(--border-radius-sm,5px)] transition-colors " +
  "hover:bg-background-hover hover:text-foreground focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-ring " +
  "disabled:cursor-default disabled:opacity-40 disabled:hover:bg-transparent"
const QUIET = `${BUTTON} text-foreground-muted`
const PLAIN = `${BUTTON} text-foreground`

function Glyph({ name }: { name: Icon }) {
  return (
    <svg className="size-4 flex-none" aria-hidden="true">
      <use href={`#${name}`} />
    </svg>
  )
}

/**
 * The line a view answers a button on (the gallery's `#status`, views/base.css): 12 px in the
 * muted colour, no border (the preflight gives every element a solid style), 8 px under the
 * surface, and no room at all while it has nothing to say. It is a
 * live region from the start, so a message arriving in it is announced. Nothing writes to it
 * yet: the surface says the answers to its operations in its own notices (design §6.3); it is
 * here so the view has the reading contract's status line (§10.3), drawn as the gallery's.
 */
export function ViewStatus() {
  return (
    <div
      data-chrome="status"
      role="status"
      className="mt-2 border-none text-xs leading-normal text-foreground-muted empty:mt-0 data-[kind=bad]:text-danger-text"
    />
  )
}

export interface ViewChromeProps {
  host: Host
  canReload: boolean
  languageChoice: LanguageChoice
  themeChoice: ThemeChoice
}

export function ViewChrome({ host, canReload, languageChoice, themeChoice }: ViewChromeProps) {
  const t = useTranslations("mcpViews.deckViewer")
  const [folded, setFolded] = useState(false)
  const [full, setFull] = useState(false)
  const [open, setOpen] = useState(false)
  const menu = useRef<HTMLSpanElement>(null)
  const panel = useRef<HTMLDivElement>(null)
  const opened = useRef(false)
  const panelId = useId()

  const bindFold = useCallback((node: HTMLButtonElement | null) => host.bindFold(node, setFolded), [host])
  const bindFullScreen = useCallback((node: HTMLButtonElement | null) => host.bindFullScreen(node, setFull), [host])

  // Measured as it opens and moved inside the view's edges; the host is told the new size after each open and close.
  useLayoutEffect(() => {
    if (!open && !opened.current) return
    opened.current = true
    const node = panel.current
    if (open && node) {
      const box = node.getBoundingClientRect()
      const room = document.documentElement.clientWidth
      const shift = Math.max(0, PANEL_EDGE - box.left) - Math.max(0, box.right - (room - PANEL_EDGE))
      if (shift) node.style.transform = `translateX(${Math.round(shift)}px)`
    }
    host.reportSize()
  }, [open, host])

  useEffect(() => {
    if (!open) return
    const onKey = (event: KeyboardEvent) => { if (event.key === "Escape") setOpen(false) }
    const onClick = (event: MouseEvent) => {
      if (!menu.current?.contains(event.target as Node)) setOpen(false)
    }
    document.addEventListener("keydown", onKey)
    document.addEventListener("click", onClick)
    return () => {
      document.removeEventListener("keydown", onKey)
      document.removeEventListener("click", onClick)
    }
  }, [open])

  const foldLabel = t(folded ? "unfold" : "fold")
  const fullLabel = t(full ? "exitFullScreen" : "fullScreen")
  // The gallery's `#settings-panel` select and label (views/base.css), in the host's border width.
  const select = "cursor-pointer rounded-[var(--border-radius-sm,5px)] border-[length:var(--border-width-regular,1px)] border-border bg-transparent px-1.5 py-1 text-xs text-foreground"
  const label = "flex flex-col gap-[3px] text-[11px] text-foreground-muted"

  return (
    <div className="flex flex-none items-center gap-1">
      <button type="button" data-chrome="reload" className={QUIET} disabled={!canReload} onClick={host.reload} aria-label={t("reload")} title={t("reload")}>
        <Glyph name="i-refresh" />
      </button>
      {/* The button is the span's line, aligned to its top: on its baseline the line also held
          the font's descent, a px taller than the button with some fonts and the header with it. */}
      <span ref={menu} className="relative flex-none">
        <button
          type="button"
          data-chrome="settings"
          className={`${QUIET} align-top`}
          aria-expanded={open}
          aria-controls={open ? panelId : undefined}
          aria-label={t("settings")}
          title={t("settings")}
          onClick={() => setOpen((was) => !was)}
        >
          <Glyph name="i-settings" />
        </button>
        {open && (
          <div
            ref={panel}
            id={panelId}
            data-chrome="settings-panel"
            className="absolute right-0 top-[calc(100%+6px)] z-10 mt-0 flex min-w-[168px] flex-col gap-2 rounded-[var(--border-radius-md,8px)] border-[length:var(--border-width-regular,1px)] border-border bg-card px-[11px] py-2.5 text-sm leading-normal text-foreground shadow-[var(--shadow-float)]"
          >
            <label className={label}>
              {t("language")}
              <select data-chrome="lang" name="language" className={select} value={languageChoice} onChange={(e) => host.setLanguage(e.target.value as LanguageChoice)}>
                <option value="default">{t("languageDefault")}</option>
                <option value="en">{t("languageEnglish")}</option>
                <option value="ja">{t("languageJapanese")}</option>
              </select>
            </label>
            <label className={label}>
              {t("theme")}
              <select data-chrome="theme" name="theme" className={select} value={themeChoice} onChange={(e) => host.setTheme(e.target.value as ThemeChoice)}>
                <option value="default">{t("themeDefault")}</option>
                <option value="dark">{t("themeDark")}</option>
                <option value="light">{t("themeLight")}</option>
              </select>
            </label>
          </div>
        )}
      </span>
      <button ref={bindFold} type="button" data-chrome="fold" className={QUIET} aria-label={foldLabel} title={foldLabel}>
        <Glyph name={folded ? "i-chev-down" : "i-chev-up"} />
      </button>
      <button ref={bindFullScreen} type="button" data-chrome="fullscreen" className={PLAIN} aria-label={fullLabel} title={fullLabel}>
        <Glyph name={full ? "i-shrink" : "i-expand"} />
      </button>
    </div>
  )
}
