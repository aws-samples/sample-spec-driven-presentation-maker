// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
"use client"

import { ThemeProvider as NextThemesProvider, useTheme } from "next-themes"
import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react"
import {
  BRIGHTNESS_KEY, COLOR_THEMES, COLOR_THEME_KEY, DEFAULT_BRIGHTNESS, DEFAULT_COLOR_THEME, ORG_THEMES_KEY, THEME_ID_RE,
  applyChromeColor, applyTheme, composeThemes, orgThemesFromView, pickTheme, readOrgCache, resolveTheme, writeOrgCache,
  type OrgThemes, type OrgThemesView, type ThemeRow,
} from "@/lib/colorTheme"

/** The organisation pack a view names: what Settings shows of it. */
export interface OrgPackInfo {
  name: string
  version: string | null
  description: string | null
}

/** What is known of the organisation pack: no answer yet, an answer that failed, or the pack (null: there is none). */
export type OrgPackState =
  | { status: "loading" }
  | { status: "failed" }
  | { status: "ready"; pack: OrgPackInfo | null }

interface ColorThemeContextValue {
  /** The id of the theme drawn. */
  colorTheme: string
  setColorTheme: (id: string) => void
  /** The themes to choose from: the organisation's, then the built-in ones it leaves. */
  themes: readonly ThemeRow[]
  /** The organisation's default theme (its id), when its pack names one. */
  orgDefault: string | null
  /** The organisation pack of the last `GET /org-pack` answer. */
  orgPack: OrgPackState
  /** Take the themes and the pack of a `GET /org-pack` answer, and keep them for the next first paint. */
  applyOrgPack: (view: OrgThemesView) => void
  /** `GET /org-pack` failed: the pack is unknown (the kept themes stay). */
  orgPackFailed: () => void
}

const ColorThemeContext = createContext<ColorThemeContextValue>({
  colorTheme: DEFAULT_COLOR_THEME,
  setColorTheme: () => {},
  themes: COLOR_THEMES,
  orgDefault: null,
  orgPack: { status: "loading" },
  applyOrgPack: () => {},
  orgPackFailed: () => {},
})

/** The colour theme in use, the themes there are, the organisation's, and the setters. */
export function useColorTheme() {
  return useContext(ColorThemeContext)
}

/** The stored choice: any id of the id form, kept even when no theme has it now. */
function readStored(): string | null {
  try {
    const stored = localStorage.getItem(COLOR_THEME_KEY)
    return stored !== null && THEME_ID_RE.test(stored) ? stored : null
  } catch {
    return null
  }
}

function packInfo(pack: unknown): OrgPackInfo | null {
  if (typeof pack !== "object" || pack === null) return null
  const { name, version, description } = pack as Record<string, unknown>
  if (typeof name !== "string") return null
  return {
    name,
    version: typeof version === "string" ? version : null,
    description: typeof description === "string" ? description : null,
  }
}

interface Read {
  stored: string | null
  org: OrgThemes | null
}

function ColorThemeProvider({ children }: { children: React.ReactNode }) {
  // null until the stored choice and the cached organisation themes have been read after mount.
  const [read, setRead] = useState<Read | null>(null)
  const [orgPack, setOrgPack] = useState<OrgPackState>({ status: "loading" })

  // Read both after mount (the head script has already drawn with them), and follow a change
  // made in another tab.
  useEffect(() => {
    const sync = () => setRead({ stored: readStored(), org: readOrgCache() })
    const onStorage = (event: StorageEvent) => {
      if (event.key === null || event.key === COLOR_THEME_KEY || event.key === ORG_THEMES_KEY) sync()
    }
    sync()
    window.addEventListener("storage", onStorage)
    return () => window.removeEventListener("storage", onStorage)
  }, [])

  const org = read?.org ?? null
  const themes = useMemo(() => composeThemes(COLOR_THEMES, org), [org])
  const orgDefault = org?.default ?? null
  const row = useMemo(
    () => (read === null ? null : pickTheme(read.stored, orgDefault, themes)),
    [read, orgDefault, themes],
  )

  useEffect(() => {
    if (row) applyTheme(row)
  }, [row])

  const setColorTheme = useCallback((id: string) => {
    if (!resolveTheme(id, themes)) return
    try {
      localStorage.setItem(COLOR_THEME_KEY, id)
    } catch {
      // Storage is unavailable: the choice holds for this page only.
    }
    setRead((current) => ({ stored: id, org: current?.org ?? null }))
  }, [themes])

  const applyOrgPack = useCallback((view: OrgThemesView) => {
    const next = orgThemesFromView(view)
    writeOrgCache(next)
    setOrgPack({ status: "ready", pack: packInfo(view.pack) })
    setRead((current) => ({ stored: current ? current.stored : readStored(), org: next }))
  }, [])

  const orgPackFailed = useCallback(() => setOrgPack({ status: "failed" }), [])

  const value = useMemo(
    () => ({ colorTheme: row?.id ?? DEFAULT_COLOR_THEME, setColorTheme, themes, orgDefault, orgPack, applyOrgPack, orgPackFailed }),
    [row, setColorTheme, themes, orgDefault, orgPack, applyOrgPack, orgPackFailed],
  )
  return (
    <ColorThemeContext.Provider value={value}>
      <ThemeChromeSync row={row} />
      {children}
    </ColorThemeContext.Provider>
  )
}

/**
 * The browser's own chrome takes the navigation's ground of the theme and brightness in use.
 * Until both are known (the stored theme read, next-themes resolved) the head script's colour
 * stays: the default theme's colour would otherwise show for a frame at hydration.
 */
function ThemeChromeSync({ row }: { row: ThemeRow | null }) {
  const { resolvedTheme } = useTheme()

  useEffect(() => {
    if (!resolvedTheme || row === null) return
    const brightness = resolvedTheme === "light" ? "light" : "dark"
    applyChromeColor(row, brightness)
  }, [resolvedTheme, row])

  return null
}

export function AppearanceProvider({ children }: { children: React.ReactNode }) {
  return (
    <NextThemesProvider
      attribute="data-theme"
      storageKey={BRIGHTNESS_KEY}
      defaultTheme={DEFAULT_BRIGHTNESS}
      enableSystem
      disableTransitionOnChange
    >
      <ColorThemeProvider>{children}</ColorThemeProvider>
    </NextThemesProvider>
  )
}
