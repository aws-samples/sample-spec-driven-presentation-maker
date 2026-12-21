// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * useSlashPickerItems — Lazy, lifetime-cached prompt/template/style candidates, plus the
 * built-in output format (always offered, even when a fetch fails).
 * `prompts: false` leaves the prompt presets out (the preset form takes them from its page's list).
 */

"use client"

import { useCallback, useEffect, useRef, useState } from "react"
import { useLocale } from "next-intl"
import { FORMAT_HTML_ITEM, type PickerItem } from "@/lib/slashToken"
import { sortPresets, toPickerItem, type PromptPreset } from "@/lib/promptPresets"
import { fetchStyles, fetchTemplates, listPromptPresets } from "@/services/deckService"
import { visibleOnly } from "@/lib/hiddenBuiltins"

/** The organisation's default first; the rest keep the API's order. */
function defaultFirst<T extends { default?: boolean }>(items: T[]): T[] {
  return [...items.filter((item) => item.default), ...items.filter((item) => !item.default)]
}

interface UseSlashPickerItemsResult {
  items: PickerItem[]
  loading: boolean
  ensure: () => Promise<PickerItem[]>
}

interface UseSlashPickerItemsOptions {
  /** Offer prompt presets (default true). */
  prompts?: boolean
}

export function useSlashPickerItems(idToken?: string, { prompts = true }: UseSlashPickerItemsOptions = {}): UseSlashPickerItemsResult {
  const [items, setItems] = useState<PickerItem[]>([])
  const [loading, setLoading] = useState(false)
  const promiseRef = useRef<Promise<PickerItem[]> | null>(null)
  const mountedRef = useRef(true)
  const locale = useLocale()

  useEffect(() => {
    mountedRef.current = true
    return () => {
      mountedRef.current = false
    }
  }, [])

  const ensure = useCallback((): Promise<PickerItem[]> => {
    if (!promiseRef.current) {
      setLoading(true)
      // Its own catch: a preset failure leaves templates and styles alone.
      const presets = prompts
        ? listPromptPresets(idToken ?? "").catch((): PromptPreset[] => [])
        : Promise.resolve<PromptPreset[]>([])
      const catalogue = Promise.all([
        fetchTemplates(idToken ?? ""),
        fetchStyles(idToken ?? ""),
      ])
        .then(([templates, styles]) => {
          // A hidden built-in is not offered (the Styles / Templates pages bring it back).
          const templateItems = visibleOnly(templates).map((template) => ({
            kind: "template" as const,
            name: template.name,
            description: template.description,
            source: template.kind,
            default: template.default,
            themeColors: template.theme_colors,
            fonts: template.fonts,
            layoutCount: template.layout_count,
          }))
          const styleItems = visibleOnly(styles).map((style) => ({
            kind: "style" as const,
            name: style.name,
            description: style.description,
            source: style.kind,
            default: style.default,
            html: style.html,
          }))
          return [...defaultFirst(templateItems), ...defaultFirst(styleItems)]
        })
        .catch((): PickerItem[] => [])
      promiseRef.current = Promise.all([presets, catalogue])
        .then(([presetList, catalogueItems]) => [
          ...sortPresets(presetList, locale).map(toPickerItem),
          ...catalogueItems,
          FORMAT_HTML_ITEM,
        ])
        .then((nextItems) => {
          if (mountedRef.current) setItems(nextItems)
          return nextItems
        })
        .finally(() => {
          if (mountedRef.current) setLoading(false)
        })
    }

    return promiseRef.current
  }, [idToken, locale, prompts])

  return { items, loading, ensure }
}
