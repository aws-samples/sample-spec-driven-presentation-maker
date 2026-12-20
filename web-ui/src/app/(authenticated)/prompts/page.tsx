// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * Prompts page — save, edit and delete the prompt presets the chat's `/` picker inserts.
 *
 * The list is the signed-in user's own presets, ordered by name for the UI locale.
 */

"use client"

import { useCallback, useEffect, useMemo, useState } from "react"
import { useLocale, useTranslations } from "next-intl"
import { toast } from "sonner"
import { MessageSquareText, Plus, Trash2 } from "lucide-react"
import { useAuth } from "@/hooks/useAuth"
import { AppShell } from "@/components/AppShell"
import { ConfirmDialog } from "@/components/ConfirmDialog"
import { PromptPresetDialog } from "@/components/prompts/PromptPresetDialog"
import {
  listPromptPresets,
  createPromptPreset,
  updatePromptPreset,
  deletePromptPreset,
  type PromptPresetWriteResult,
} from "@/services/deckService"
import { PROMPT_COUNT_MAX, sortPresets, type PromptPreset, type PromptPresetInput } from "@/lib/promptPresets"

export default function PromptsPage() {
  const t = useTranslations("promptsPage")
  const tCommon = useTranslations("common")
  const locale = useLocale()
  const auth = useAuth()
  const idToken = auth.user?.id_token
  const [presets, setPresets] = useState<PromptPreset[]>([])
  const [loading, setLoading] = useState(true)
  const [loadFailed, setLoadFailed] = useState(false)
  // `preset` stays set while the dialog closes, so its title does not switch mid-animation.
  const [dialog, setDialog] = useState<{ open: boolean; preset?: PromptPreset }>({ open: false })
  const [deleteTarget, setDeleteTarget] = useState<PromptPreset | null>(null)

  // State is set only after the request settles (the effect below starts it).
  const load = useCallback(async () => {
    if (!idToken) return
    try {
      setPresets(await listPromptPresets(idToken))
      setLoadFailed(false)
    } catch {
      setLoadFailed(true)
    }
    setLoading(false)
  }, [idToken])

  useEffect(() => { load() }, [load])

  const retry = () => {
    setLoading(true)
    setLoadFailed(false)
    load()
  }

  const sorted = useMemo(() => sortPresets(presets, locale), [presets, locale])
  const atLimit = presets.length >= PROMPT_COUNT_MAX

  const drop = (id: string) => setPresets(prev => prev.filter(p => p.id !== id))

  const handleSave = async (input: PromptPresetInput): Promise<boolean> => {
    if (!idToken) return false
    const target = dialog.preset
    let result: PromptPresetWriteResult
    try {
      result = target
        ? await updatePromptPreset(target.id, input, idToken)
        : await createPromptPreset(input, idToken)
    } catch {
      toast.error(t("saveFailed"))
      return false
    }
    if (result.status === 200 && result.prompt) {
      const saved = result.prompt
      setPresets(prev => [...prev.filter(p => p.id !== saved.id), saved])
      toast(t("saved", { name: saved.title }))
      return true
    }
    // A 404 means "deleted elsewhere" only for an update; a create keeps the form and its text.
    if (result.status === 404 && target) {
      drop(target.id)
      toast.error(t("goneError"))
      return true
    }
    toast.error(result.status === 409 ? t("conflictError") : t("saveFailed"))
    return false
  }

  const handleDelete = async (target: PromptPreset) => {
    setDeleteTarget(null)
    if (!idToken) return
    let status: number
    try {
      status = (await deletePromptPreset(target.id, idToken)).status
    } catch {
      status = 0
    }
    if (status === 200) {
      drop(target.id)
      toast(t("deleted", { name: target.title }))
    } else if (status === 404) {
      drop(target.id)
      toast.error(t("goneError"))
    } else {
      toast.error(t("deleteFailed"))
    }
  }

  const openCreate = () => setDialog({ open: true })

  return (
    <AppShell>
      <div className="flex-1 overflow-y-auto">
        <div className="max-w-5xl mx-auto px-5 sm:px-8 py-8 sm:py-12">
          <div className="flex items-center justify-between gap-4 mb-8">
            <div>
              <h1 className="text-3xl font-semibold tracking-[-0.03em] leading-tight">{t("title")}</h1>
              <p className="text-sm text-foreground-muted mt-1">{t("subtitle")}</p>
            </div>
            {!loading && !loadFailed && presets.length > 0 && (
              <button
                onClick={openCreate}
                disabled={atLimit}
                title={atLimit ? t("limitReached", { max: PROMPT_COUNT_MAX }) : undefined}
                className="shrink-0 flex items-center gap-1.5 px-3 py-1.5 text-sm rounded-lg font-medium bg-brand-teal/20 text-brand-teal hover:bg-brand-teal/30 disabled:opacity-40 disabled:cursor-not-allowed transition-colors"
              >
                <Plus className="h-4 w-4" aria-hidden="true" />
                {t("create")}
              </button>
            )}
          </div>

          {loading ? (
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
              {[...Array(3)].map((_, i) => (
                <div key={i} className="h-[120px] rounded-xl bg-foreground/[0.03] animate-pulse" />
              ))}
            </div>
          ) : loadFailed ? (
            <div className="flex flex-col items-center gap-3 py-16 text-center">
              <p className="text-sm text-foreground-muted">{t("loadFailed")}</p>
              <button
                onClick={retry}
                className="px-3 py-1.5 text-sm rounded-lg border border-border hover:bg-foreground/[0.04] transition-colors"
              >
                {tCommon("retry")}
              </button>
            </div>
          ) : presets.length === 0 ? (
            <div className="flex flex-col items-center gap-3 py-16 text-center">
              <MessageSquareText className="h-8 w-8 text-foreground/15" aria-hidden="true" />
              <h2 className="text-sm font-medium">{t("emptyTitle")}</h2>
              <p className="text-sm text-foreground-muted max-w-md">{t("emptyHint")}</p>
              <button
                onClick={openCreate}
                className="mt-2 flex items-center gap-1.5 px-3 py-1.5 text-sm rounded-lg font-medium bg-brand-teal/20 text-brand-teal hover:bg-brand-teal/30 transition-colors"
              >
                <Plus className="h-4 w-4" aria-hidden="true" />
                {t("emptyCreate")}
              </button>
            </div>
          ) : (
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
              {sorted.map(preset => (
                <div
                  key={preset.id}
                  className="group relative rounded-xl border border-border bg-foreground/[0.02] hover:border-border-hover transition-all duration-200"
                >
                  <button
                    onClick={() => setDialog({ open: true, preset })}
                    aria-label={t("editLabel", { name: preset.title })}
                    className="w-full h-full text-left p-4 pr-11 rounded-xl focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-teal"
                  >
                    <h3 className="text-sm font-medium truncate">{preset.title}</h3>
                    {preset.description && (
                      <p className="text-xs text-foreground-muted mt-1 line-clamp-2">{preset.description}</p>
                    )}
                    <p className="text-xs text-foreground-secondary mt-2 whitespace-pre-wrap break-words line-clamp-3">{preset.body}</p>
                  </button>
                  <button
                    onClick={() => setDeleteTarget(preset)}
                    aria-label={t("deleteLabel", { name: preset.title })}
                    className="absolute top-3 right-3 p-1.5 rounded-md text-foreground-muted hover:text-danger-text hover:bg-danger/10 opacity-0 group-hover:opacity-100 focus-visible:opacity-100 transition-all"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>

      <PromptPresetDialog
        open={dialog.open}
        initial={dialog.preset}
        presets={presets}
        idToken={idToken}
        onOpenChange={open => setDialog(prev => ({ ...prev, open }))}
        onSave={handleSave}
      />

      <ConfirmDialog
        open={!!deleteTarget}
        onOpenChange={open => { if (!open) setDeleteTarget(null) }}
        title={t("deleteTitle")}
        description={<>{t.rich("deleteDescription", { name: () => <span className="font-medium text-foreground">{deleteTarget?.title}</span> })}</>}
        confirmLabel={tCommon("delete")}
        variant="destructive"
        onConfirm={() => deleteTarget && handleDelete(deleteTarget)}
      />
    </AppShell>
  )
}
