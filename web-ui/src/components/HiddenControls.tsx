// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * Controls for hidden built-ins on the Styles / Templates pages: the "Hidden (N)" switch
 * beside a section heading, and the hide / show button on a built-in's card.
 */

"use client"

import { Eye, EyeOff } from "lucide-react"
import { useTranslations } from "next-intl"

/** "Hidden (N)": lists the hidden built-ins too while on. Nothing when none is hidden. */
export function ShowHiddenToggle({ count, on, onChange }: { count: number; on: boolean; onChange: (on: boolean) => void }) {
  const t = useTranslations("hiddenBuiltins")
  if (!count && !on) return null
  return (
    <button
      type="button"
      onClick={() => onChange(!on)}
      aria-pressed={on}
      className={`inline-flex items-center gap-1.5 px-2 py-1 rounded-lg text-xs transition-colors ${
        on ? "text-foreground bg-foreground/[0.06]" : "text-foreground-muted hover:text-foreground"
      }`}
    >
      {on ? <Eye className="h-3.5 w-3.5" /> : <EyeOff className="h-3.5 w-3.5" />}
      {t("hiddenToggle", { count })}
    </button>
  )
}

/**
 * Hide (a visible built-in) or show (a hidden one). `disabled` when it is the last one the
 * user can see; the title then says why.
 */
export function HideButton({ name, hidden, disabled, onToggle, className = "" }: {
  name: string
  hidden: boolean
  disabled?: boolean
  onToggle: () => void
  className?: string
}) {
  const t = useTranslations("hiddenBuiltins")
  const label = hidden ? t("showAria", { name }) : t("hideAria", { name })
  return (
    <button
      type="button"
      onClick={e => { e.stopPropagation(); if (!disabled) onToggle() }}
      disabled={disabled}
      aria-label={label}
      title={disabled ? t("lastVisible") : label}
      className={`p-1 rounded transition-colors disabled:cursor-not-allowed disabled:opacity-40 text-foreground-muted hover:text-foreground ${className}`}
    >
      {hidden ? <Eye className="h-3.5 w-3.5" /> : <EyeOff className="h-3.5 w-3.5" />}
    </button>
  )
}
