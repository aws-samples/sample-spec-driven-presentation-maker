// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
"use client"

/**
 * PromptPresetDialog — the form that creates or edits a prompt preset (name, description, body).
 *
 * Checks the input with the shared rules (`presetProblem`) before calling `onSave` and shows the
 * problem under its field. The form mounts with the dialog, so its fields start from `initial`
 * each time it opens.
 *
 * The body has the chat's `/` picker: a template, style or format inserts its token at the cursor,
 * another prompt preset inserts a copy of its body (the preset being edited is not offered). The
 * prompt candidates come from `presets`, the page's current list, so they follow its edits. While
 * the picker is open, Esc closes it and leaves the dialog open.
 */

import { useEffect, useId, useRef, useState } from "react"
import { useLocale, useTranslations } from "next-intl"
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { SlashPickerPopup, slashOptionId } from "@/components/chat/SlashPickerPopup"
import { useCompositionSafe } from "@/hooks/useCompositionSafe"
import { useSlashPicker } from "@/hooks/useSlashPicker"
import { useSlashPickerItems } from "@/hooks/useSlashPickerItems"
import {
  PROMPT_BODY_MAX,
  PROMPT_DESCRIPTION_MAX,
  PROMPT_TITLE_MAX,
  normalizePreset,
  presetProblem,
  sortPresets,
  toPickerItem,
  type PresetProblem,
  type PromptPreset,
  type PromptPresetInput,
} from "@/lib/promptPresets"

interface PromptPresetDialogProps {
  open: boolean
  /** The preset being edited; absent when creating one. */
  initial?: PromptPreset
  /** The user's presets, offered in the body's `/` picker (`initial` left out). */
  presets?: PromptPreset[]
  /** Token for loading the `/` picker's templates and styles. */
  idToken?: string
  onOpenChange: (open: boolean) => void
  /** Saves the normalized input; resolves true when the dialog should close. */
  onSave: (input: PromptPresetInput) => Promise<boolean>
}

type Field = keyof PromptPresetInput

type PickerSource = ReturnType<typeof useSlashPickerItems>

export function PromptPresetDialog({ open, initial, presets, idToken, onOpenChange, onSave }: PromptPresetDialogProps) {
  const t = useTranslations("promptsPage")
  const locale = useLocale()
  // Kept here, not in the form, so templates and styles load once for every time the dialog
  // opens; the presets come from the page's list instead of a second fetch.
  const catalogue = useSlashPickerItems(idToken, { prompts: false })
  const editingId = initial?.id
  const slash: PickerSource = {
    ...catalogue,
    // The presets join once the catalogue has loaded: while the picker says "Loading…" nothing
    // can be chosen, as in the chat.
    items: catalogue.loading ? catalogue.items : [
      ...sortPresets((presets ?? []).filter(p => p.id !== editingId), locale).map(toPickerItem),
      ...catalogue.items,
    ],
  }
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent
        showCloseButton={false}
        aria-describedby={undefined}
        // An open `/` picker takes Esc first (its textarea reports aria-expanded).
        onEscapeKeyDown={e => {
          if (e.target instanceof HTMLElement && e.target.getAttribute("aria-expanded") === "true") e.preventDefault()
        }}
        className="gap-0 p-0 bg-popover border-border sm:max-w-lg motion-reduce:animate-none"
      >
        <DialogHeader className="border-b border-border px-5 py-4">
          <DialogTitle className="text-sm font-semibold">{initial ? t("editTitle") : t("createTitle")}</DialogTitle>
        </DialogHeader>
        <PresetForm initial={initial} slash={slash} onCancel={() => onOpenChange(false)} onSave={onSave} onSaved={() => onOpenChange(false)} />
      </DialogContent>
    </Dialog>
  )
}

function PresetForm({ initial, slash, onCancel, onSave, onSaved }: {
  initial?: PromptPreset
  slash: PickerSource
  onCancel: () => void
  onSave: (input: PromptPresetInput) => Promise<boolean>
  onSaved: () => void
}) {
  const t = useTranslations("promptsPage")
  const tCommon = useTranslations("common")
  const id = useId()
  const [values, setValues] = useState<PromptPresetInput>({
    title: initial?.title ?? "",
    description: initial?.description ?? "",
    body: initial?.body ?? "",
  })
  const [problem, setProblem] = useState<{ field: Field; message: string } | null>(null)
  const [saving, setSaving] = useState(false)
  const bodyRef = useRef<HTMLTextAreaElement>(null)
  const listboxId = `${id}-slash`
  const { onCompositionStart, onCompositionEnd, getIsComposing } = useCompositionSafe()
  const { ensure } = slash

  const messageFor = (p: PresetProblem): string => {
    switch (p) {
      case "nul": return t("problemNul")
      case "title-required": return t("problemTitleRequired")
      case "title-too-long": return t("problemTitleTooLong", { max: PROMPT_TITLE_MAX })
      case "description-too-long": return t("problemDescriptionTooLong", { max: PROMPT_DESCRIPTION_MAX })
      case "body-required": return t("problemBodyRequired")
      case "body-too-long": return t("problemBodyTooLong", { max: PROMPT_BODY_MAX })
    }
  }

  const fieldFor = (p: PresetProblem): Field => {
    if (p === "nul") return (["title", "description", "body"] as const).find(f => values[f].includes("\0")) ?? "body"
    if (p.startsWith("title")) return "title"
    if (p.startsWith("description")) return "description"
    return "body"
  }

  const update = (field: Field, value: string) => {
    setValues(prev => ({ ...prev, [field]: value }))
    if (problem?.field === field) setProblem(null)
  }

  const picker = useSlashPicker({
    textareaRef: bodyRef,
    value: values.body,
    setValue: next => update("body", next),
    items: slash.items,
  })

  useEffect(() => {
    if (picker.open) void ensure()
  }, [ensure, picker.open])

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    if (saving) return
    const input = normalizePreset(values)
    const p = presetProblem(input)
    if (p) { setProblem({ field: fieldFor(p), message: messageFor(p) }); return }
    setProblem(null)
    setSaving(true)
    try {
      if (await onSave(input)) onSaved()
    } finally {
      setSaving(false)
    }
  }

  const inputClass = "w-full rounded-lg bg-foreground/[0.04] border border-border focus:border-brand-teal/40 focus:ring-1 focus:ring-brand-teal/20 px-3 py-2 text-sm text-foreground placeholder:text-foreground-muted outline-none transition-colors"
  const labelClass = "block text-xs font-medium text-foreground-muted mb-1.5"
  const errorFor = (field: Field) => problem?.field === field
    ? <p id={`${id}-${field}-error`} role="alert" className="text-xs text-danger-text mt-1">{problem.message}</p>
    : null
  const describedBy = (field: Field, extra?: string) =>
    [problem?.field === field ? `${id}-${field}-error` : null, extra].filter(Boolean).join(" ") || undefined

  return (
    <form onSubmit={handleSubmit} noValidate>
      <div className="px-5 py-5 space-y-4">
        <div>
          <label htmlFor={`${id}-title`} className={labelClass}>{t("titleLabel")}</label>
          <input
            id={`${id}-title`}
            autoFocus
            value={values.title}
            onChange={e => update("title", e.target.value)}
            placeholder={t("titlePlaceholder")}
            aria-invalid={problem?.field === "title" || undefined}
            aria-describedby={describedBy("title")}
            className={inputClass}
          />
          {errorFor("title")}
        </div>
        <div>
          <label htmlFor={`${id}-description`} className={labelClass}>
            {t("descriptionLabel")} <span className="text-foreground-muted">{t("optional")}</span>
          </label>
          <input
            id={`${id}-description`}
            value={values.description}
            onChange={e => update("description", e.target.value)}
            placeholder={t("descriptionPlaceholder")}
            aria-invalid={problem?.field === "description" || undefined}
            aria-describedby={describedBy("description")}
            className={inputClass}
          />
          {errorFor("description")}
        </div>
        <div>
          <label htmlFor={`${id}-body`} className={labelClass}>{t("bodyLabel")}</label>
          <textarea
            ref={bodyRef}
            id={`${id}-body`}
            value={values.body}
            onChange={e => {
              update("body", e.target.value)
              picker.onInputChange(e.target.value, e.target.selectionStart)
            }}
            onKeyDown={e => { picker.onKeyDown(e, getIsComposing(e)) }}
            onSelect={picker.onSelectionChange}
            onFocus={() => void ensure()}
            onCompositionStart={onCompositionStart}
            onCompositionEnd={onCompositionEnd}
            placeholder={t("bodyPlaceholder")}
            rows={8}
            aria-invalid={problem?.field === "body" || undefined}
            aria-describedby={describedBy("body", `${id}-body-hint`)}
            aria-expanded={picker.open}
            aria-controls={listboxId}
            aria-activedescendant={picker.open && picker.filtered[picker.activeIndex]
              ? slashOptionId(listboxId, picker.activeIndex)
              : undefined}
            className={`${inputClass} resize-y min-h-[160px]`}
          />
          {errorFor("body")}
          <p id={`${id}-body-hint`} className="text-xs text-foreground-muted mt-1.5">{t("bodyHint")}</p>
        </div>
      </div>
      <div className="flex justify-end gap-2 px-5 py-4 border-t border-border">
        <button
          type="button"
          onClick={onCancel}
          className="px-3 py-1.5 text-sm rounded-lg border border-border hover:bg-foreground/[0.04] transition-colors"
        >
          {tCommon("cancel")}
        </button>
        <button
          type="submit"
          disabled={saving}
          className="px-4 py-1.5 text-sm rounded-lg font-medium bg-brand-teal/20 text-brand-teal hover:bg-brand-teal/30 disabled:opacity-40 disabled:cursor-not-allowed transition-colors"
        >
          {tCommon("save")}
        </button>
      </div>
      <SlashPickerPopup
        open={picker.open}
        query={picker.query}
        items={slash.items}
        filtered={picker.filtered}
        activeIndex={picker.activeIndex}
        onActiveIndexChange={index => picker.setActiveIndex(index)}
        onSelect={picker.select}
        onKindChange={picker.setKind}
        loading={slash.loading}
        textareaRef={bodyRef}
        listboxId={listboxId}
      />
    </form>
  )
}
