// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
"use client"

/**
 * One asset in detail: a large preview on the page's background, the reference to copy, and
 * for the user's own assets the name (the reference key; renaming asks first: decks that use
 * the old name stop showing it), tags, description, kind, intended background and delete.
 * Standard (organisation and built-in) and external assets are view-only.
 */

import { useState } from "react"
import { useTranslations } from "next-intl"
import { Copy, Trash2, X } from "lucide-react"
import { AssetApiError, deleteAsset, updateAsset, type AssetView, type RulesPayload } from "@/services/assetService"
import { rejectKey } from "@/lib/assets/rejectReason"
import { ConfirmDialog } from "@/components/ConfirmDialog"
import { TagEditor } from "@/components/assets/TagEditor"
import { AssetKindSelect } from "@/components/assets/AssetKindSelect"
import { AssetBackgroundButtons } from "@/components/assets/AssetBackgroundButtons"
import { BackgroundToggle, backgroundProps, type PreviewBackground } from "@/components/assets/BackgroundToggle"
import { cn } from "@/lib/utils"

function errorKey(error: unknown): string {
  return rejectKey(error instanceof AssetApiError ? error.code : null)
}

export function AssetDetailPanel({ asset, rules, idToken, bg, onBgChange, onClose, onUpdated, onDeleted, onNotify, onImageError }: {
  asset: AssetView
  rules: RulesPayload
  idToken: string
  bg: PreviewBackground
  onBgChange: (bg: PreviewBackground) => void
  onClose: () => void
  onUpdated: (before: AssetView, after: AssetView) => void
  onDeleted: (asset: AssetView, sourceEmptied: boolean) => void
  onNotify: (message: string, type?: "success" | "error") => void
  onImageError: () => void
}) {
  const t = useTranslations("assetsPage")
  const tAll = useTranslations()
  const tMeta = useTranslations("assetMeta")
  const [name, setName] = useState(asset.key)
  const [nameError, setNameError] = useState<string | null>(null)
  const [renameTo, setRenameTo] = useState<string | null>(null)
  const [tags, setTags] = useState(asset.tags)
  const [description, setDescription] = useState(asset.description)
  const [saving, setSaving] = useState(false)
  const [saveError, setSaveError] = useState<string | null>(null)
  const [confirmDelete, setConfirmDelete] = useState(false)
  const [meta, setMeta] = useState({ kind: asset.kind ?? "", background: asset.background ?? "" })
  const paint = backgroundProps(bg)
  const editable = asset.editable && asset.sourceKind === "user"
  const dirty = JSON.stringify(tags) !== JSON.stringify(asset.tags) || description !== asset.description
  const removed = asset.sanitized?.removed ?? []

  const copyRef = async () => {
    try {
      await navigator.clipboard.writeText(asset.ref)
      onNotify(t("refCopied", { ref: asset.ref }))
    } catch {
      onNotify(t("copyFailed"), "error")
    }
  }

  const commitName = () => {
    const next = name.trim()
    if (!next || next === asset.key) {
      setName(asset.key)
      setNameError(null)
      return
    }
    if (!new RegExp(rules.assetNamePattern).test(next)) {
      setNameError("assetRejects.name_invalid")
      return
    }
    setRenameTo(next)
  }

  const rename = async (next: string) => {
    setRenameTo(null)
    setSaving(true)
    try {
      const updated = await updateAsset(idToken, asset.source, asset.key, { key: next })
      setNameError(null)
      onUpdated(asset, updated)
    } catch (e) {
      setNameError(errorKey(e))
    } finally {
      setSaving(false)
    }
  }

  const saveDetails = async () => {
    if (description.length > rules.maxDescriptionLength) {
      setSaveError("assetRejects.description_too_long")
      return
    }
    setSaving(true)
    setSaveError(null)
    try {
      const updated = await updateAsset(idToken, asset.source, asset.key, { tags, description })
      onUpdated(asset, updated)
      onNotify(t("saved"))
    } catch (e) {
      setSaveError(errorKey(e))
    } finally {
      setSaving(false)
    }
  }

  /** Save a kind or background right away ("" clears it). */
  const saveMeta = async (field: "kind" | "background", value: string) => {
    const before = meta
    setMeta({ ...meta, [field]: value })
    setSaving(true)
    setSaveError(null)
    try {
      const updated = await updateAsset(idToken, asset.source, asset.key, { [field]: value })
      onUpdated(asset, updated)
      onNotify(t("saved"))
    } catch (e) {
      setMeta(before)
      setSaveError(errorKey(e))
    } finally {
      setSaving(false)
    }
  }

  const remove = async () => {
    setConfirmDelete(false)
    setSaving(true)
    try {
      const result = await deleteAsset(idToken, asset.source, asset.key)
      onDeleted(asset, result.sourceEmptied)
    } catch (e) {
      onNotify(tAll(errorKey(e)), "error")
      setSaving(false)
    }
  }

  const facts = [
    asset.format.toUpperCase(),
    asset.width && asset.height ? t("dimensions", { width: asset.width, height: asset.height }) : null,
    asset.bytes ? t("size", { kb: Math.max(1, Math.round(asset.bytes / 1024)) }) : null,
  ].filter(Boolean).join(" · ")

  return (
    <aside aria-labelledby="asset-detail-title" className="flex flex-col gap-4 rounded-xl border border-border bg-foreground/[0.02] p-4">
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <h2 id="asset-detail-title" className="truncate text-sm font-semibold">{asset.label}</h2>
          <p className="text-xs text-foreground-muted">{t(`kind.${asset.sourceKind}`)} · {asset.source}</p>
        </div>
        <div className="flex items-center gap-2">
          <BackgroundToggle value={bg} onChange={onBgChange} />
          <button type="button" onClick={onClose} className="rounded-md p-1 text-foreground-muted hover:text-foreground" aria-label={tAll("common.close")}>
            <X className="h-4 w-4" />
          </button>
        </div>
      </div>

      <div className={`flex aspect-video items-center justify-center rounded-lg border border-border p-6 ${paint.className}`} style={paint.style}>
        <img src={asset.url} alt={asset.label} onError={onImageError} className="max-h-full max-w-full object-contain" />
      </div>
      {facts && <p className="text-xs text-foreground-muted">{facts}</p>}

      <div className="flex items-center gap-2">
        <code className="min-w-0 flex-1 truncate rounded bg-foreground/[0.04] px-2 py-1 text-xs">{asset.ref}</code>
        <button
          type="button"
          onClick={copyRef}
          className="flex items-center gap-1 rounded-md border border-border px-2 py-1 text-xs hover:bg-foreground/[0.04]"
          aria-label={t("copyRefAria", { ref: asset.ref })}
        >
          <Copy className="h-3 w-3" />
          {t("copyRef")}
        </button>
      </div>

      {removed.length > 0 && (
        <p className="text-xs text-foreground-muted">
          {t("removedOnImport", {
            items: removed.map((kind) => (t.has(`removedKinds.${kind}`) ? t(`removedKinds.${kind}`) : kind)).join(t("removedSeparator")),
          })}
        </p>
      )}

      {editable ? (
        <div className="flex flex-col gap-3">
          <div className="flex flex-col gap-1">
            <label htmlFor="asset-detail-name" className="text-xs text-foreground-muted">{t("keyLabel")}</label>
            <input
              id="asset-detail-name"
              value={name}
              disabled={saving}
              onChange={(e) => { setName(e.target.value); setNameError(null) }}
              onBlur={commitName}
              onKeyDown={(e) => {
                if (e.key === "Enter" && !e.nativeEvent.isComposing) { e.preventDefault(); commitName() }
                if (e.key === "Escape") { setName(asset.key); setNameError(null) }
              }}
              aria-invalid={!!nameError}
              className={cn(
                "rounded-md border bg-foreground/[0.03] px-2 py-1 text-sm outline-none",
                nameError ? "border-danger-text/60" : "border-border focus:border-brand-teal/40",
              )}
            />
            {nameError && <span className="text-xs text-danger-text">{tAll(nameError)}</span>}
          </div>
          <div className="flex flex-col gap-1">
            <label htmlFor="asset-detail-tags" className="text-xs text-foreground-muted">{t("tagsLabel")}</label>
            <TagEditor id="asset-detail-tags" tags={tags} onChange={setTags} disabled={saving} />
          </div>
          <div className="flex flex-col gap-1">
            <label htmlFor="asset-detail-description" className="text-xs text-foreground-muted">
              {t("descriptionLabel")} <span>· {t("descriptionNote")}</span>
            </label>
            <textarea
              id="asset-detail-description"
              value={description}
              disabled={saving}
              rows={3}
              onChange={(e) => setDescription(e.target.value)}
              placeholder={t("descriptionPlaceholder")}
              className="resize-none rounded-md border border-border bg-foreground/[0.03] px-2 py-1 text-sm outline-none placeholder:text-foreground-muted focus:border-brand-teal/40"
            />
          </div>
          <AssetKindSelect
            id="asset-detail-kind"
            value={meta.kind}
            rules={rules}
            onChange={(value) => saveMeta("kind", value)}
            disabled={saving}
          />
          <AssetBackgroundButtons
            id="asset-detail-background"
            value={meta.background}
            onChange={(value) => saveMeta("background", value)}
            disabled={saving}
          />
          {saveError && <p className="text-xs text-danger-text">{tAll(saveError)}</p>}
          <div className="flex items-center justify-between gap-2">
            <button
              type="button"
              onClick={() => setConfirmDelete(true)}
              disabled={saving}
              className="flex items-center gap-1 rounded-md px-2 py-1 text-xs text-danger-text hover:bg-danger/10 disabled:opacity-50"
            >
              <Trash2 className="h-3.5 w-3.5" />
              {t("deleteAsset")}
            </button>
            <button
              type="button"
              onClick={saveDetails}
              disabled={saving || !dirty}
              className="rounded-lg bg-brand-teal/20 px-3 py-1.5 text-sm font-medium text-here-text hover:bg-brand-teal/30 disabled:opacity-40"
            >
              {tAll("common.save")}
            </button>
          </div>
        </div>
      ) : (
        <div className="flex flex-col gap-2">
          <p className="text-sm text-foreground-secondary">{asset.description || <span className="text-foreground-muted">{t("noDescription")}</span>}</p>
          <div className="flex flex-wrap gap-1">
            {asset.tags.length > 0
              ? asset.tags.map((tag) => <span key={tag} className="rounded bg-foreground/[0.06] px-1.5 py-0.5 text-xs">{tag}</span>)
              : <span className="text-xs text-foreground-muted">{t("noTags")}</span>}
          </div>
          {asset.kind && (
            <p className="text-xs text-foreground-muted">
              {tMeta("kindLabel")}: {tMeta.has(`kinds.${asset.kind}`) ? tMeta(`kinds.${asset.kind}`) : asset.kind}
            </p>
          )}
          {asset.background && (
            <p className="text-xs text-foreground-muted">
              {tMeta("backgroundLabel")}: {tMeta.has(`backgrounds.${asset.background}`) ? tMeta(`backgrounds.${asset.background}`) : asset.background}
            </p>
          )}
          <p className="text-xs text-foreground-muted">{t("readOnlyNote")}</p>
        </div>
      )}

      <ConfirmDialog
        open={renameTo !== null}
        onOpenChange={(open) => { if (!open) { setRenameTo(null); setName(asset.key) } }}
        title={t("renameTitle", { name: renameTo ?? "" })}
        description={t("renameDescription")}
        confirmLabel={t("rename")}
        onConfirm={() => renameTo && rename(renameTo)}
      />
      <ConfirmDialog
        open={confirmDelete}
        onOpenChange={setConfirmDelete}
        title={t("deleteAssetTitle", { name: asset.label })}
        description={t("deleteAssetDescription")}
        confirmLabel={tAll("common.delete")}
        variant="destructive"
        onConfirm={remove}
      />
    </aside>
  )
}
