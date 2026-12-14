// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * useBuiltinHiding — hide and show built-ins on the Styles / Templates pages.
 *
 * Optimistic: the item changes at once and goes back if the server refuses. Hiding offers
 * an undo toast; "show hidden" is page state (the hidden items are listed only on request).
 */

"use client"

import { useState, type Dispatch, type SetStateAction } from "react"
import { useTranslations } from "next-intl"
import { toast } from "sonner"
import { setBuiltinHidden } from "@/services/deckService"
import type { HiddenKind, HideableItem } from "@/lib/hiddenBuiltins"

export function useBuiltinHiding<T extends HideableItem>(
  kind: HiddenKind,
  idToken: string | undefined,
  setItems: Dispatch<SetStateAction<T[]>>,
) {
  const t = useTranslations("hiddenBuiltins")
  const [showHidden, setShowHidden] = useState(false)

  const mark = (name: string, hidden: boolean) =>
    setItems(prev => prev.map(i => (i.name === name ? { ...i, hidden } : i)))

  const setHidden = async (name: string, hidden: boolean, offerUndo = true): Promise<void> => {
    if (!idToken) return
    mark(name, hidden)
    const error = await setBuiltinHidden(kind, name, hidden, idToken)
    if (error) {
      mark(name, !hidden)
      toast.error(hidden ? t("hideFailed", { name }) : t("showFailed", { name }))
      return
    }
    if (hidden && offerUndo) {
      toast(t("hiddenToast", { name }), {
        action: { label: t("undo"), onClick: () => { void setHidden(name, false, false) } },
      })
    }
  }

  return { showHidden, setShowHidden, setHidden }
}
