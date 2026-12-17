// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
"use client"

/**
 * A labelled choice of an asset's kind or intended background (design §17.7). The options come
 * from `rules.kinds` / `rules.backgrounds` plus "Not set" (""); a value without a translation
 * shows as it is.
 */

import { useTranslations } from "next-intl"
import type { RulesPayload } from "@/services/assetService"
import { cn } from "@/lib/utils"

export type AssetMetaField = "kind" | "background"

export function AssetMetaSelect({ id, field, value, rules, onChange, disabled, label = true, className }: {
  id?: string
  field: AssetMetaField
  value: string
  rules: RulesPayload
  onChange: (value: string) => void
  disabled?: boolean
  /** Show the label and help text above the select (false: the label goes to `aria-label`). */
  label?: boolean
  className?: string
}) {
  const t = useTranslations("assetMeta")
  const choices = field === "kind" ? rules.kinds : rules.backgrounds
  const group = field === "kind" ? "kinds" : "backgrounds"
  const optionLabel = (v: string) => (t.has(`${group}.${v}`) ? t(`${group}.${v}`) : v)
  const labelText = field === "kind" ? t("kindLabel") : t("backgroundLabel")
  // A stored value the rules no longer list stays visible instead of turning into "Not set".
  const options = value && !choices.includes(value) ? [...choices, value] : choices

  const select = (
    <select
      id={id}
      value={value}
      disabled={disabled}
      onChange={(e) => onChange(e.target.value)}
      aria-label={label ? undefined : labelText}
      className={cn(
        "rounded-md border border-border bg-foreground/[0.03] px-2 py-1 text-sm outline-none focus:border-brand-teal/40 disabled:opacity-60",
        className,
      )}
    >
      <option value="">{t("none")}</option>
      {options.map((v) => <option key={v} value={v}>{optionLabel(v)}</option>)}
    </select>
  )
  if (!label) return select
  return (
    <div className="flex flex-col gap-1">
      <label htmlFor={id} className="text-xs text-foreground-muted">{labelText}</label>
      {select}
      {field === "background" && <span className="text-xs text-foreground-muted">{t("backgroundHelp")}</span>}
    </div>
  )
}
