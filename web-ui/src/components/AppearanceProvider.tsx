// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
"use client"

import { ThemeProvider as NextThemesProvider, useTheme } from "next-themes"
import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react"
import {
  BRIGHTNESS_KEY, COLOR_THEMES, COLOR_THEME_KEY, DEFAULT_BRIGHTNESS, DEFAULT_COLOR_THEME,
  applyChromeColor, applyColorTheme, isColorTheme, type ColorTheme,
} from "@/lib/colorTheme"

interface ColorThemeContextValue {
  colorTheme: string
  setColorTheme: (id: string) => void
  themes: readonly ColorTheme[]
}

const ColorThemeContext = createContext<ColorThemeContextValue>({
  colorTheme: DEFAULT_COLOR_THEME,
  setColorTheme: () => {},
  themes: COLOR_THEMES,
})

/** The colour theme in use, the themes there are, and the setter Settings calls. */
export function useColorTheme() {
  return useContext(ColorThemeContext)
}

/** The stored choice. An id this build does not know draws the default and stays stored. */
function readStored(): string {
  try {
    const stored = localStorage.getItem(COLOR_THEME_KEY)
    return isColorTheme(stored) ? stored : DEFAULT_COLOR_THEME
  } catch {
    return DEFAULT_COLOR_THEME
  }
}

function ColorThemeProvider({ children }: { children: React.ReactNode }) {
  // null until the stored choice has been read after mount.
  const [colorTheme, setColorThemeState] = useState<string | null>(null)

  // Hydrate from localStorage after mount (the head script has already set the attribute),
  // and follow a change made in another tab.
  useEffect(() => {
    const sync = () => {
      const stored = readStored()
      setColorThemeState(stored)
      applyColorTheme(stored)
    }
    const onStorage = (event: StorageEvent) => {
      if (event.key === null || event.key === COLOR_THEME_KEY) sync()
    }
    sync()
    window.addEventListener("storage", onStorage)
    return () => window.removeEventListener("storage", onStorage)
  }, [])

  const setColorTheme = useCallback((id: string) => {
    const next = isColorTheme(id) ? id : DEFAULT_COLOR_THEME
    try {
      if (next === DEFAULT_COLOR_THEME) localStorage.removeItem(COLOR_THEME_KEY)
      else localStorage.setItem(COLOR_THEME_KEY, next)
    } catch {
      // Storage is unavailable: the choice holds for this page only.
    }
    setColorThemeState(next)
    applyColorTheme(next)
  }, [])

  const value = useMemo(
    () => ({ colorTheme: colorTheme ?? DEFAULT_COLOR_THEME, setColorTheme, themes: COLOR_THEMES }),
    [colorTheme, setColorTheme],
  )
  return (
    <ColorThemeContext.Provider value={value}>
      <ThemeChromeSync colorTheme={colorTheme} />
      {children}
    </ColorThemeContext.Provider>
  )
}

/**
 * The browser's own chrome takes the navigation's ground of the theme and brightness in use.
 * Until both are known (the stored theme read, next-themes resolved) the head script's colour
 * stays: the default theme's colour would otherwise show for a frame at hydration.
 */
function ThemeChromeSync({ colorTheme }: { colorTheme: string | null }) {
  const { resolvedTheme } = useTheme()

  useEffect(() => {
    if (!resolvedTheme || colorTheme === null) return
    const brightness = resolvedTheme === "light" ? "light" : "dark"
    applyChromeColor(colorTheme, brightness)
  }, [resolvedTheme, colorTheme])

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
