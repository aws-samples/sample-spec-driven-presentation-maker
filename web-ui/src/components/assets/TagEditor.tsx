// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
"use client"

/** Tags as chips; Enter or a comma adds what was typed, the chip's × removes it. */

import { useState } from "react"
import { useTranslations } from "next-intl"
import { X } from "lucide-react"
import { cn } from "@/lib/utils"

export function TagEditor({ tags, onChange, disabled, invalid, id }: {
  tags: string[]
  onChange: (tags: string[]) => void
  disabled?: boolean
  invalid?: boolean
  id?: string
}) {
  const t = useTranslations("assetTray")
  const [draft, setDraft] = useState("")

  const commit = (text: string) => {
    const added = text.split(",").map((tag) => tag.trim()).filter(Boolean)
    if (added.length === 0) return
    const seen = new Set(tags.map((tag) => tag.toLowerCase()))
    const next = [...tags]
    for (const tag of added) {
      if (seen.has(tag.toLowerCase())) continue
      seen.add(tag.toLowerCase())
      next.push(tag)
    }
    onChange(next)
  }

  return (
    <div
      className={cn(
        "flex flex-wrap items-center gap-1 rounded-md border bg-foreground/[0.03] px-1.5 py-1",
        invalid ? "border-danger-text/60" : "border-border focus-within:border-brand-teal/40",
      )}
    >
      {tags.map((tag) => (
        <span key={tag} className="inline-flex items-center gap-0.5 rounded bg-foreground/[0.06] px-1.5 py-0.5 text-xs">
          {tag}
          {!disabled && (
            <button
              type="button"
              onClick={() => onChange(tags.filter((other) => other !== tag))}
              className="text-foreground-muted hover:text-foreground"
              aria-label={t("removeTagAria", { tag })}
            >
              <X className="h-3 w-3" />
            </button>
          )}
        </span>
      ))}
      <input
        id={id}
        value={draft}
        disabled={disabled}
        onChange={(e) => {
          const value = e.target.value
          if (value.includes(",")) {
            commit(value)
            setDraft("")
          } else {
            setDraft(value)
          }
        }}
        onKeyDown={(e) => {
          if (e.key === "Enter" && !e.nativeEvent.isComposing) {
            e.preventDefault()
            commit(draft)
            setDraft("")
          } else if (e.key === "Backspace" && !draft && tags.length > 0) {
            onChange(tags.slice(0, -1))
          }
        }}
        onBlur={() => {
          if (draft.trim()) {
            commit(draft)
            setDraft("")
          }
        }}
        placeholder={tags.length === 0 ? t("tagInputPlaceholder") : undefined}
        aria-label={t("tagInputAria")}
        className="min-w-[6rem] flex-1 bg-transparent px-1 py-0.5 text-sm outline-none placeholder:text-foreground-muted disabled:opacity-50"
      />
    </div>
  )
}
