// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * Templates page — Browse, upload, and manage PPTX templates.
 *
 * Design: Dark editorial × minimal luxury. Notion/Slack quality line.
 * Cards show template metadata (colors, fonts, layouts) at a glance.
 */

"use client"

import { useState, useEffect, useRef, useCallback } from "react"
import { useTranslations } from "next-intl"
import { useAuth } from "@/hooks/useAuth"
import { AppShell } from "@/components/AppShell"
import { ConfirmDialog } from "@/components/ConfirmDialog"
import {
  fetchTemplates,
  downloadTemplate,
  uploadTemplate,
  deleteTemplate,
  updateTemplateDescription,
  updateBuiltinTemplateNote,
  renameTemplate,
  type TemplateEntry,
} from "@/services/deckService"
import { Download, Trash2, Upload, FileText, Type, LayoutGrid, X } from "lucide-react"
import { canHide } from "@/lib/hiddenBuiltins"
import { ownItems, standardItems } from "@/lib/libraryGroups"
import { useBuiltinHiding } from "@/hooks/useBuiltinHiding"
import { onOrgPackChange } from "@/services/orgPackService"
import { HideButton, ShowHiddenToggle } from "@/components/HiddenControls"

export default function TemplatesPage() {
  const t = useTranslations("templatesPage")
  const tCommon = useTranslations("common")
  const auth = useAuth()
  const idToken = auth.user?.id_token
  const [templates, setTemplates] = useState<TemplateEntry[]>([])
  const [loading, setLoading] = useState(true)
  // The list could not be read (the Local library call failed, or the API did): an error and a retry.
  const [loadFailed, setLoadFailed] = useState(false)
  const [uploadOpen, setUploadOpen] = useState(false)
  const [deleteConfirm, setDeleteConfirm] = useState<string | null>(null)
  const [toast, setToast] = useState<{ message: string; type: "success" | "error" } | null>(null)
  const hiding = useBuiltinHiding("templates", idToken, setTemplates)

  const showToast = (message: string, type: "success" | "error" = "success") => {
    setToast({ message, type })
    setTimeout(() => setToast(null), 3000)
  }

  const refresh = useCallback(async () => {
    if (!idToken) return
    try {
      setTemplates(await fetchTemplates(idToken))
      setLoadFailed(false)
    } catch {
      setLoadFailed(true)
    }
    setLoading(false)
  }, [idToken])

  useEffect(() => { refresh() }, [refresh])
  // An organisation pack installed or removed in Settings changes the Standard group.
  useEffect(() => onOrgPackChange(() => { void refresh() }), [refresh])

  const retryLoad = () => {
    setLoading(true)
    setLoadFailed(false)
    void refresh()
  }

  const handleDownload = async (name: string) => {
    if (!idToken) return
    try {
      await downloadTemplate(name, idToken)
    } catch {
      showToast(t("downloadFailed"), "error")
    }
  }

  const handleUpdateDescription = async (name: string, description: string) => {
    if (!idToken) return
    const result = await updateTemplateDescription(name, description, idToken)
    if (result.error) { showToast(result.error, "error"); return }
    setTemplates(prev => prev.map(t => t.name === name ? { ...t, description } : t))
  }

  const handleUpdateBuiltinNote = async (name: string, description: string) => {
    if (!idToken) return
    const result = await updateBuiltinTemplateNote(name, description, idToken)
    if (result.error) { showToast(result.error, "error"); return }
    setTemplates(prev => prev.map(t => t.name === name && t.kind !== "user" ? { ...t, description } : t))
  }

  const handleRename = async (oldName: string, newName: string): Promise<string | null> => {
    if (!idToken) return t("notAuthenticated")
    if (!/^[a-zA-Z0-9_-]+$/.test(newName)) return t("renameCharsError")
    // A listed organisation template's name is the organisation's, not just taken.
    const taken = templates.find(t => t.name === newName)
    if (taken) return taken.kind === "org" ? tCommon("nameReserved") : t("nameExists")
    const result = await renameTemplate(oldName, newName, idToken)
    if (result.error) return result.code === "name_reserved" ? tCommon("nameReserved") : result.error
    setTemplates(prev => prev.map(t => t.name === oldName ? { ...t, name: newName } : t))
    return null
  }

  const handleDelete = async (name: string) => {
    if (!idToken) return
    const result = await deleteTemplate(name, idToken)
    if (result.error) { showToast(result.error, "error"); return }
    setTemplates(prev => prev.filter(t => t.name !== name))
    setDeleteConfirm(null)
    showToast(t("deleted", { name }))
  }

  const handleUploadComplete = async () => {
    setUploadOpen(false)
    await refresh()
  }

  // One "Standard" group for the organisation's and the built-in templates (default, org, builtin).
  const userTemplates = ownItems(templates)
  const standardTemplates = standardItems(templates)
  const hiddenCount = standardTemplates.filter(t => t.hidden).length
  const shownStandard = hiding.showHidden ? standardTemplates : standardTemplates.filter(t => !t.hidden)

  return (
    <AppShell>
      <div className="flex-1 overflow-y-auto">
        {loading ? (
          <div className="max-w-5xl mx-auto px-5 sm:px-8 py-8 sm:py-12">
            <div className="mb-8">
              <h1 className="text-3xl font-semibold tracking-[-0.03em] leading-tight">{t("title")}</h1>
              <p className="text-sm text-foreground-muted mt-1">{t("subtitle")}</p>
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
              {[...Array(4)].map((_, i) => (
                <div key={i} className="h-[168px] rounded-xl bg-foreground/[0.03] animate-pulse" />
              ))}
            </div>
          </div>
        ) : (
          <div className="max-w-5xl mx-auto px-5 sm:px-8 py-8 sm:py-12">
            <div className="flex items-center justify-between mb-8">
              <div>
                <h1 className="text-3xl font-semibold tracking-[-0.03em] leading-tight">{t("title")}</h1>
                <p className="text-sm text-foreground-muted mt-1">{t("subtitle")}</p>
              </div>
            </div>

            {loadFailed ? (
              <div className="flex flex-col items-center gap-3 py-16 text-center">
                <p className="text-sm text-foreground-muted">{t("loadFailed")}</p>
                <button
                  onClick={retryLoad}
                  className="px-3 py-1.5 text-sm rounded-lg border border-border hover:bg-foreground/[0.04] transition-colors"
                >
                  {tCommon("retry")}
                </button>
              </div>
            ) : (
            <div className="flex flex-col gap-10">
              {/* My Templates */}
              <section>
                <h2 className="text-xs font-semibold text-foreground-muted uppercase tracking-wider mb-4">{t("myTemplates")}</h2>
                <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
                  {userTemplates.map(t => (
                    <TemplateCard
                      key={t.name}
                      template={t}
                      onDownload={handleDownload}
                      onDelete={name => setDeleteConfirm(name)}
                      onEditDescription={handleUpdateDescription}
                      onRename={handleRename}
                    />
                  ))}
                  {/* Upload card */}
                  <button
                    className="rounded-xl border-2 border-dashed border-border hover:border-brand-teal/30 bg-transparent hover:bg-brand-teal/[0.03] flex flex-col items-center justify-center gap-3 transition-all duration-200 cursor-pointer group min-h-[120px]"
                    onClick={() => setUploadOpen(true)}
                  >
                    <Upload className="h-6 w-6 text-foreground/30 group-hover:text-foreground/60 transition-colors duration-200" />
                    <span className="text-xs text-foreground-muted group-hover:text-foreground-secondary font-medium transition-colors duration-200">{t("uploadTemplate")}</span>
                  </button>
                </div>
              </section>

              {/* Standard templates: the organisation's and the built-in ones */}
              <section>
                <div className="flex items-center justify-between mb-4">
                  <h2 className="text-xs font-semibold text-foreground-muted uppercase tracking-wider">{t("standardTemplates")}</h2>
                  <ShowHiddenToggle count={hiddenCount} on={hiding.showHidden} onChange={hiding.setShowHidden} />
                </div>
                <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
                  {shownStandard.map(t => (
                    <TemplateCard
                      key={t.name}
                      template={t}
                      onDownload={handleDownload}
                      onEditDescription={handleUpdateBuiltinNote}
                      onToggleHidden={() => hiding.setHidden(t.name, !t.hidden)}
                      hideDisabled={!t.hidden && !canHide(templates, { ...t, hidden: !!t.hidden })}
                    />
                  ))}
                </div>
              </section>
            </div>
            )}
          </div>
        )}
      </div>

      {/* Upload dialog */}
      {uploadOpen && (
        <UploadDialog
          idToken={idToken!}
          onClose={() => setUploadOpen(false)}
          onComplete={handleUploadComplete}
          onError={msg => showToast(msg, "error")}
        />
      )}

      {/* Delete confirmation */}
      <ConfirmDialog
        open={!!deleteConfirm}
        onOpenChange={(open) => { if (!open) setDeleteConfirm(null) }}
        title={t("deleteTemplateTitle")}
        description={<>{t.rich("deleteDescription", { name: () => <span className="font-medium text-foreground">{deleteConfirm}</span> })}</>}
        confirmLabel={tCommon("delete")}
        variant="destructive"
        onConfirm={() => deleteConfirm && handleDelete(deleteConfirm)}
      />

      {/* Toast */}
      {toast && (
        <div className={`fixed bottom-6 left-1/2 -translate-x-1/2 z-50 px-4 py-2.5 rounded-lg text-sm font-medium shadow-lg animate-in fade-in slide-in-from-bottom-2 duration-200 ${
          toast.type === "error" ? "bg-danger/20 text-danger-text border border-danger/20" : "bg-foreground/20 text-foreground border border-foreground/20"
        }`}>
          {toast.message}
        </div>
      )}
    </AppShell>
  )
}

// ── Template Card ──

function TemplateCard({ template, onDownload, onDelete, onEditDescription, onRename, onToggleHidden, hideDisabled }: {
  template: TemplateEntry
  onDownload: (name: string) => void
  /** Standard templates only: hide or show this template. */
  onToggleHidden?: () => void
  hideDisabled?: boolean
  onDelete?: (name: string) => void
  onEditDescription?: (name: string, description: string) => void
  onRename?: (oldName: string, newName: string) => Promise<string | null>
}) {
  const t = useTranslations("templatesPage")
  const tCommon = useTranslations("common")
  const [editing, setEditing] = useState(false)
  const [editValue, setEditValue] = useState(template.description || "")
  const [renaming, setRenaming] = useState(false)
  const [renameValue, setRenameValue] = useState(template.name)
  const [renameError, setRenameError] = useState("")
  const colors = template.theme_colors || {}
  const paletteColors = [
    colors.accent1, colors.accent2, colors.accent3,
    colors.accent4, colors.accent5, colors.accent6,
  ].filter(Boolean) as string[]

  const bgColor = colors.background || null
  const textColor = colors.text || null
  const fonts = template.fonts || {}
  const fontDisplay = [fonts.halfwidth, fonts.fullwidth].filter(Boolean).join(" / ")

  const handleDescSubmit = () => {
    const trimmed = editValue.trim()
    if (trimmed !== (template.description || "")) {
      onEditDescription?.(template.name, trimmed)
    }
    setEditing(false)
  }

  const handleRenameSubmit = async () => {
    const trimmed = renameValue.trim()
    if (!trimmed || trimmed === template.name) { setRenaming(false); setRenameError(""); return }
    if (!/^[a-zA-Z0-9_-]+$/.test(trimmed)) { setRenameError(t("renameCharsShort")); return }
    const err = await onRename?.(template.name, trimmed)
    if (err) { setRenameError(err); return }
    setRenaming(false)
    setRenameError("")
  }

  return (
    <div className={`group relative rounded-xl border border-border bg-foreground/[0.02] hover:border-border-hover transition-all duration-200 overflow-hidden ${template.hidden ? "opacity-50" : ""}`}>
      {/* Theme preview strip — shows background + text color identity */}
      {bgColor && (
        <div
          className="h-10 w-full flex items-center justify-center px-3"
          style={{ backgroundColor: bgColor }}
        >
          {textColor && (
            <span className="text-[11px] font-medium opacity-70 tracking-wide" style={{ color: textColor }}>
              Aa
            </span>
          )}
          {paletteColors.length > 0 && (
            <div className="flex items-center gap-1 ml-auto">
              {paletteColors.slice(0, 5).map((c, i) => (
                <div
                  key={i}
                  className="w-2.5 h-2.5 rounded-full ring-1 ring-black/10"
                  style={{ backgroundColor: c }}
                />
              ))}
            </div>
          )}
        </div>
      )}

      <div className="p-4">
        {/* Header: name + actions */}
        <div className="flex items-start justify-between gap-2 mb-1">
          <div className="flex-1 min-w-0">
            <div className="flex items-center gap-2">
              {renaming ? (
                <span className="flex flex-col" onClick={e => e.stopPropagation()}>
                  <input
                    autoFocus
                    value={renameValue}
                    onChange={e => { setRenameValue(e.target.value); setRenameError("") }}
                    onBlur={handleRenameSubmit}
                    onKeyDown={e => { if (e.key === "Enter") { e.preventDefault(); handleRenameSubmit() } if (e.key === "Escape") { setRenaming(false); setRenameValue(template.name); setRenameError("") } }}
                    className={`text-sm font-semibold bg-foreground/[0.06] rounded px-1.5 py-0.5 -ml-1.5 outline-none ring-1 transition-colors ${renameError ? "ring-danger-text/60" : "ring-brand-teal/40 focus:ring-brand-teal/60"}`}
                  />
                  {renameError && <span className="text-[11px] text-danger-text mt-0.5">{renameError}</span>}
                </span>
              ) : (
                <h3
                  className={`text-sm font-semibold truncate ${onRename ? "cursor-text rounded px-1.5 py-0.5 -ml-1.5 hover:bg-foreground/[0.04] transition-colors" : ""}`}
                  onClick={onRename ? e => { e.stopPropagation(); setRenaming(true); setRenameValue(template.name) } : undefined}
                >
                  {template.name}
                </h3>
              )}
              {template.kind === "user" && !renaming && (
                <span className="text-[11px] text-foreground-secondary font-medium shrink-0">{t("custom")}</span>
              )}
              {template.default && (
                <span className="shrink-0 rounded bg-foreground/[0.06] px-1 text-[11px] text-foreground-muted">{tCommon("defaultBadge")}</span>
              )}
            </div>
            {template.kind === "user" && template.shadows?.includes("org") && (
              <p className="text-xs text-foreground-muted mt-1">{t("shadowsStandard")}</p>
            )}
            {/* Description — editable when an update handler is available. */}
            {editing ? (
              <textarea
                autoFocus
                value={editValue}
                onChange={e => setEditValue(e.target.value)}
                onBlur={handleDescSubmit}
                onKeyDown={e => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); handleDescSubmit() } if (e.key === "Escape") { setEditValue(template.description || ""); setEditing(false) } }}
                rows={2}
                className="w-full mt-1 rounded-md bg-foreground/[0.04] border border-brand-teal/30 focus:border-brand-teal/50 px-2 py-1 text-xs text-foreground placeholder:text-foreground-muted resize-none outline-none transition-colors"
                placeholder={t("descPlaceholder")}
              />
            ) : onEditDescription ? (
              <p
                className="text-xs text-foreground-muted mt-1 line-clamp-2 leading-relaxed cursor-text rounded px-1 -mx-1 hover:bg-foreground/[0.04] transition-colors"
                onClick={e => { e.stopPropagation(); setEditing(true) }}
              >
                {template.description || <span className="text-foreground-muted italic">{t("addDescription")}</span>}
              </p>
            ) : template.description ? (
              <p className="text-xs text-foreground-muted mt-1 line-clamp-2 leading-relaxed">{template.description}</p>
            ) : null}
          </div>

          {/* Action buttons — fade in on hover */}
          <div className={`flex items-center gap-0.5 shrink-0 transition-opacity duration-150 ${template.hidden ? "" : "opacity-0 group-hover:opacity-100 focus-within:opacity-100"}`}>
            {onToggleHidden && (
              <HideButton
                name={template.name}
                hidden={!!template.hidden}
                disabled={hideDisabled}
                onToggle={onToggleHidden}
                className="p-1.5 rounded-md hover:bg-foreground/[0.06]"
              />
            )}
            <button
              onClick={() => onDownload(template.name)}
              className="p-1.5 rounded-md text-foreground-muted hover:text-foreground hover:bg-foreground/[0.06] transition-colors"
              aria-label={t("downloadAria", { name: template.name })}
            >
              <Download className="h-3.5 w-3.5" />
            </button>
            {onDelete && (
              <button
                onClick={() => onDelete(template.name)}
                className="p-1.5 rounded-md text-foreground-muted hover:text-danger-text hover:bg-danger/10 transition-colors"
                aria-label={t("deleteAria", { name: template.name })}
              >
                <Trash2 className="h-3.5 w-3.5" />
              </button>
            )}
          </div>
        </div>

        {/* Metadata row — only render if any metadata exists */}
        {(fontDisplay || template.layout_count > 0) && (
        <div className="flex items-center gap-4 mt-3 pt-3 border-t border-border">
          {/* Font */}
          {fontDisplay && (
            <div className="flex items-center gap-1.5 text-xs text-foreground-muted">
              <Type className="h-3 w-3 shrink-0 opacity-50" />
              <span>{fontDisplay}</span>
            </div>
          )}

          {/* Layout count */}
          {template.layout_count > 0 && (
            <div className="flex items-center gap-1.5 text-xs text-foreground-muted ml-auto">
              <LayoutGrid className="h-3 w-3 shrink-0 opacity-50" />
              <span>{template.layout_count}</span>
            </div>
          )}
        </div>
        )}
      </div>
    </div>
  )
}

// ── Upload Dialog ──

function UploadDialog({ idToken, onClose, onComplete, onError }: {
  idToken: string
  onClose: () => void
  onComplete: () => void
  onError: (msg: string) => void
}) {
  const t = useTranslations("templatesPage")
  const tCommon = useTranslations("common")
  const [file, setFile] = useState<File | null>(null)
  const [description, setDescription] = useState("")
  const [uploading, setUploading] = useState(false)
  const [dragOver, setDragOver] = useState(false)
  const fileInputRef = useRef<HTMLInputElement>(null)

  const handleDrop = (e: React.DragEvent) => {
    e.preventDefault()
    setDragOver(false)
    const f = e.dataTransfer.files[0]
    if (f?.name.endsWith(".pptx")) setFile(f)
  }

  const handleSubmit = async () => {
    if (!file) return
    setUploading(true)
    try {
      const result = await uploadTemplate(file, description, idToken)
      if (result.error) { onError(result.code === "name_reserved" ? tCommon("nameReserved") : result.error); return }
      onComplete()
    } catch {
      onError(t("uploadFailed"))
    } finally {
      setUploading(false)
    }
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 backdrop-blur-sm" onClick={onClose}>
      <div
        className="border border-border-hover rounded-xl w-full max-w-md mx-4 bg-popover shadow-[var(--shadow-lift)] animate-in fade-in zoom-in-95 duration-150"
        onClick={e => e.stopPropagation()}
        role="dialog"
        aria-modal="true"
        aria-labelledby="upload-title"
      >
        {/* Header */}
        <div className="flex items-center justify-between px-5 py-4 border-b border-border">
          <h2 id="upload-title" className="text-sm font-semibold">{t("uploadTemplate")}</h2>
          <button
            onClick={onClose}
            className="p-1 rounded-md text-foreground-muted hover:text-foreground transition-colors"
            aria-label={tCommon("close")}
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {/* Body */}
        <div className="px-5 py-5 space-y-4">
          {/* Drop zone */}
          <div
            className={`relative rounded-lg border-2 border-dashed transition-all duration-200 ${
              dragOver
                ? "border-brand-teal/50 bg-brand-teal/[0.05]"
                : file
                  ? "border-brand-teal/30 bg-brand-teal/[0.03]"
                  : "border-border-hover hover:border-foreground/20"
            } p-6 text-center cursor-pointer`}
            onDragOver={e => { e.preventDefault(); setDragOver(true) }}
            onDragLeave={() => setDragOver(false)}
            onDrop={handleDrop}
            onClick={() => fileInputRef.current?.click()}
          >
            {file ? (
              <div className="flex items-center justify-center gap-2">
                <FileText className="h-5 w-5 text-foreground/70" />
                <span className="text-sm font-medium text-foreground/80">{file.name}</span>
                <button
                  onClick={e => { e.stopPropagation(); setFile(null) }}
                  className="p-0.5 rounded text-foreground-muted hover:text-foreground"
                >
                  <X className="h-3.5 w-3.5" />
                </button>
              </div>
            ) : (
              <>
                <Upload className="h-8 w-8 text-foreground/15 mx-auto mb-2" />
                <p className="text-sm text-foreground-muted">
                  {t.rich("dropHint", { ext: (chunks) => <span className="text-foreground-secondary font-medium">{chunks}</span> })}
                </p>
              </>
            )}
            <input
              ref={fileInputRef}
              type="file"
              accept=".pptx"
              className="hidden"
              onChange={e => {
                const f = e.target.files?.[0]
                if (f) setFile(f)
                e.target.value = ""
              }}
            />
          </div>

          {/* Description */}
          <div>
            <label htmlFor="template-desc" className="block text-xs font-medium text-foreground-muted mb-1.5">
              {t("descriptionLabel")} <span className="text-foreground-muted">{t("optional")}</span>
            </label>
            <textarea
              id="template-desc"
              value={description}
              onChange={e => setDescription(e.target.value)}
              placeholder={t("descPlaceholder")}
              rows={2}
              className="w-full rounded-lg bg-foreground/[0.04] border border-border focus:border-brand-teal/40 focus:ring-1 focus:ring-brand-teal/20 px-3 py-2 text-sm text-foreground placeholder:text-foreground-muted resize-none outline-none transition-colors"
            />
          </div>
        </div>

        {/* Footer */}
        <div className="flex justify-end gap-2 px-5 py-4 border-t border-border">
          <button
            onClick={onClose}
            className="px-3 py-1.5 text-sm rounded-lg border border-border hover:bg-foreground/[0.04] transition-colors"
          >
            {tCommon("cancel")}
          </button>
          <button
            onClick={handleSubmit}
            disabled={!file || uploading}
            className="px-4 py-1.5 text-sm rounded-lg font-medium bg-brand-teal/20 text-here-text hover:bg-brand-teal/30 disabled:opacity-40 disabled:cursor-not-allowed transition-colors flex items-center gap-2"
          >
            {uploading ? (
              <>
                <span className="h-3 w-3 border-2 border-foreground/30 border-t-foreground rounded-full animate-spin" />
                {t("analyzing")}
              </>
            ) : (
              t("upload")
            )}
          </button>
        </div>
      </div>
    </div>
  )
}
