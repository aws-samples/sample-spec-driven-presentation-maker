// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * Styles page — Browse, manage, and create presentation styles.
 *
 * Uses URL hash routing (useStyleWorkspace):
 * - No hash: style list grid
 * - #/create: new style (chat open, no file until the agent saves it)
 * - #{name}: style preview (user styles get the chat panel)
 *
 * On a user style's preview (desktop), the comment tool frames areas of its slides like on a
 * deck: the page's ReviewProvider keys the drafts by `style:<name>` and the slides by number,
 * the frames collect in the style chat, and its send builds the request message in the browser
 * (`createStyleReview`, no review file).
 */

"use client"

import { useState, useEffect, useRef, useCallback, useMemo } from "react"
import { useTranslations } from "next-intl"
import { useAuth } from "@/hooks/useAuth"
import { parseHash, useStyleWorkspace } from "@/hooks/useStyleWorkspace"
import { AppShell } from "@/components/AppShell"
import { ConfirmDialog } from "@/components/ConfirmDialog"
import { fetchStyles, fetchStyleHtml, saveUserStyle, deleteUserStyle, renameUserStyle, type StyleEntry } from "@/services/deckService"
import { onOrgPackChange } from "@/services/orgPackService"
import { StyleSlidePreview } from "@/components/StyleSlidePreview"
import { buildCoverDoc, splitStyleSlides } from "@/components/StyleSlidePreview"
import { StyleChatShell } from "@/components/chat/StyleChatShell"
import { ReviewProvider, ReviewToolButton, useReview, type ReviewSubmission } from "@/deck-surface"
import { sonnerNotify } from "@/components/review/sonnerNotify"
import { useIsMobile } from "@/hooks/UseMobile"
import { createStyleReview, styleSlideKeys } from "@/lib/review/style"
import { surfaceStorage } from "@/lib/surfaceStorage"
import { canHide } from "@/lib/hiddenBuiltins"
import { ownItems, standardItems } from "@/lib/libraryGroups"
import { useBuiltinHiding } from "@/hooks/useBuiltinHiding"
import { HideButton, ShowHiddenToggle } from "@/components/HiddenControls"
import { Trash2, Palette, Download, Sparkles, Copy, MessageSquare, Pencil, MoreHorizontal } from "lucide-react"

export default function StylesPage() {
  const t = useTranslations("stylesPage")
  const tCommon = useTranslations("common")
  const auth = useAuth()
  const idToken = auth.user?.id_token
  const ws = useStyleWorkspace(idToken)

  const [styles, setStyles] = useState<StyleEntry[]>([])
  const [loading, setLoading] = useState(true)
  // The list could not be read (the Local library call failed, or the API did): an error and a retry.
  const [loadFailed, setLoadFailed] = useState(false)
  const fileInputRef = useRef<HTMLInputElement>(null)
  const [deleteConfirm, setDeleteConfirm] = useState<string | null>(null)
  const [inlineRename, setInlineRename] = useState<string | null>(null)
  const [inlineRenameValue, setInlineRenameValue] = useState("")
  const [inlineRenameError, setInlineRenameError] = useState("")
  const [toast, setToast] = useState<{ message: string; type: "success" | "error" } | null>(null)
  const [chatOpen, setChatOpen] = useState(false)
  // The style a new-style chat saved, so its workspace keeps the chat before the list has it.
  const [sessionStyle, setSessionStyle] = useState<string | null>(null)
  const isMobile = useIsMobile()
  const [styleAgentBusy, setStyleAgentBusy] = useState(false)
  const openChat = useCallback(() => setChatOpen(true), [])
  const hiding = useBuiltinHiding("styles", idToken, setStyles)

  // Comment tool: the preview's slides, keyed "1".."N"; a request reads the current HTML.
  const split = useMemo(
    () => (ws.view.mode === "preview" && ws.previewHtml ? splitStyleSlides(ws.previewHtml) : null),
    [ws.view.mode, ws.previewHtml],
  )
  const slideKeys = useMemo(() => styleSlideKeys(split?.slides.length ?? 0), [split])
  const slidesRef = useRef<string[]>([])
  useEffect(() => { slidesRef.current = split?.slides ?? [] }, [split])
  const createRequest = useCallback(async (s: ReviewSubmission) => createStyleReview(s, slidesRef.current), [])

  const showToast = (message: string, type: "success" | "error" = "success") => {
    setToast({ message, type })
    setTimeout(() => setToast(null), 3000)
  }

  // A name the organisation's pack uses is refused with `name_reserved`; say so in the user's language.
  const writeError = (result: { error?: string; code?: string }) =>
    result.code === "name_reserved" ? tCommon("nameReserved") : result.error

  const refreshStyles = useCallback(async () => {
    if (!idToken) return
    try {
      const s = await fetchStyles(idToken)
      setStyles(s)
      ws.setStyles(s)
      setLoadFailed(false)
    } catch {
      setLoadFailed(true)
    }
    setLoading(false)
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [idToken, ws.setStyles])

  useEffect(() => { refreshStyles() }, [refreshStyles])
  // An organisation pack installed or removed in Settings changes the Standard group.
  useEffect(() => onOrgPackChange(() => { void refreshStyles() }), [refreshStyles])

  const retryLoad = () => {
    setLoading(true)
    setLoadFailed(false)
    void refreshStyles()
  }

  // A new style opens with the chat; the list closes it. A preview keeps the panel as it is,
  // so a new style's chat stays as the user left it when its first save opens the preview.
  useEffect(() => {
    if (ws.view.mode === "preview") return
    setChatOpen(ws.view.mode === "create")
    setSessionStyle(null)
  }, [ws.view.mode])

  const handleImport = async (file: File) => {
    if (!idToken) return
    const html = await file.text()
    const name = file.name.replace(/\.html?$/i, "").replace(/[^a-zA-Z0-9_-]/g, "-")
    const result = await saveUserStyle(name, html, idToken)
    if (result.error) { showToast(writeError(result)!, "error"); return }
    await refreshStyles()
    showToast(t("imported", { name }))
  }

  const handleDelete = async (name: string) => {
    if (!idToken) return
    const result = await deleteUserStyle(name, idToken)
    if (result.error) { showToast(result.error, "error"); return }
    setStyles(prev => prev.filter(s => s.name !== name))
    if (ws.styleName === name) ws.navigateToList()
    setDeleteConfirm(null)
    showToast(t("deleted", { name }))
  }

  const handleExport = async (name: string) => {
    if (!idToken) return
    const html = await fetchStyleHtml(name, idToken)
    if (!html) return
    const blob = new Blob([html], { type: "text/html" })
    const url = URL.createObjectURL(blob)
    const a = document.createElement("a")
    a.href = url
    a.download = `${name}.html`
    a.click()
    URL.revokeObjectURL(url)
  }

  const handleCopyToMyStyles = async (name: string) => {
    if (!idToken) return
    const html = await fetchStyleHtml(name, idToken)
    if (!html) return
    // Replace <title> with "Copy of {original}"
    const originalTitle = html.match(/<title>(.*?)<\/title>/i)?.[1] || name
    const newHtml = html.replace(/<title>.*?<\/title>/i, `<title>Copy of ${originalTitle}</title>`)
    const now = new Date()
    const pad = (n: number) => String(n).padStart(2, "0")
    const filename = `style-${now.getFullYear()}${pad(now.getMonth() + 1)}${pad(now.getDate())}-${pad(now.getHours())}${pad(now.getMinutes())}`
    const result = await saveUserStyle(filename, newHtml, idToken)
    if (result.error) { showToast(writeError(result)!, "error"); return }
    await refreshStyles()
    showToast(t("copiedAs", { name: `Copy of ${originalTitle}` }))
  }

  // A new style has no file until the agent saves it under the name it chose
  // (and with its <title>); the workspace then follows that save.
  const handleCreateStyle = () => {
    ws.navigateToCreate()
  }

  const handleInlineRenameSubmit = async () => {
    if (!idToken || !inlineRename) return
    const newName = inlineRenameValue.trim()
    if (!newName || newName === inlineRename) { setInlineRename(null); setInlineRenameError(""); return }
    if (!/^[a-zA-Z0-9_-]+$/.test(newName)) { setInlineRenameError(t("renameCharsError")); return }
    // A listed organisation style's name is the organisation's, not just taken.
    const taken = styles.find(s => s.name === newName)
    if (taken) { setInlineRenameError(taken.kind === "org" ? tCommon("nameReserved") : t("nameExists")); return }
    const result = await renameUserStyle(inlineRename, newName, idToken)
    if (result.error) { setInlineRenameError(writeError(result)!); return }
    setInlineRename(null)
    setInlineRenameError("")
    await refreshStyles()
  }

  const currentStyle = ws.styleName ? styles.find(s => s.name === ws.styleName) : null
  const isUserStyle = currentStyle?.kind === "user" || (!!ws.styleName && ws.styleName === sessionStyle)

  // One "Standard" group for the organisation's and the built-in styles (default, org, builtin).
  const userStyles = ownItems(styles)
  const standardStyles = standardItems(styles)
  const hiddenCount = standardStyles.filter(s => s.hidden).length
  const shownStandard = hiding.showHidden ? standardStyles : standardStyles.filter(s => !s.hidden)
  const standardOpen = !!currentStyle && currentStyle.kind !== "user"
  const reviewEnabled = ws.view.mode === "preview" && !!ws.styleName && isUserStyle && !!split && !ws.previewLoading && !isMobile

  return (
    <ReviewProvider
      deckId={ws.view.mode === "preview" && ws.styleName ? `style:${ws.styleName}` : null}
      slugs={slideKeys}
      enabled={reviewEnabled}
      agentBusy={styleAgentBusy}
      openChat={openChat}
      createRequest={createRequest}
      storage={surfaceStorage}
      notify={sonnerNotify}
    >
    <AppShell
      deckName={ws.isWorkspace && ws.styleName ? ws.styleName : undefined}
      onBack={ws.isWorkspace ? ws.navigateToList : undefined}
    >
      <div className="flex-1 flex overflow-hidden">
        <div className="flex-1 overflow-y-auto" data-slide-scroller>
        {loading ? (
          /* ── Loading skeleton ── */
          <div className="max-w-5xl mx-auto px-5 sm:px-8 py-8 sm:py-12">
            <div className="flex items-center justify-between mb-8">
              <div>
                <h1 className="text-3xl font-semibold tracking-[-0.03em] leading-tight">{t("title")}</h1>
                <p className="text-sm text-foreground-muted mt-1">{t("subtitle")}</p>
              </div>
            </div>
            <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-4 gap-4">
              {[...Array(8)].map((_, i) => (
                <div key={i} className="aspect-[16/10] rounded-xl bg-foreground/[0.03] animate-pulse" />
              ))}
            </div>
          </div>
        ) : ws.view.mode === "preview" && ws.styleName ? (
          /* ── Style preview ── */
          <div>
            <div className="flex items-center gap-3 px-5 sm:px-8 py-3">
              <button
                onClick={ws.navigateToList}
                className="text-sm text-foreground-muted hover:text-foreground transition-colors"
              >
                ← {t("back")}
              </button>
              <h2 className="text-sm font-semibold">{ws.styleName}</h2>
              {standardOpen && (
                <HideButton
                  name={currentStyle.name}
                  hidden={currentStyle.hidden}
                  disabled={!currentStyle.hidden && !canHide(styles, currentStyle)}
                  onToggle={() => hiding.setHidden(currentStyle.name, !currentStyle.hidden)}
                />
              )}
              {isUserStyle && (
                <>
                  <PreviewCommentButton />
                  <button
                    onClick={() => setChatOpen(true)}
                    className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium text-here-text hover:text-brand-teal-bright border border-brand-teal/25 hover:border-brand-teal/40 bg-brand-teal/[0.06] hover:bg-brand-teal/[0.1] transition-colors"
                  >
                    <Sparkles className="h-3 w-3" />
                    {t("editWithAI")}
                  </button>
                  <PreviewMoreMenu
                    onExport={() => handleExport(ws.styleName!)}
                    onDelete={() => setDeleteConfirm(ws.styleName!)}
                  />
                </>
              )}
              {standardOpen && (
                <button
                  onClick={() => handleCopyToMyStyles(ws.styleName!)}
                  className="flex items-center gap-1.5 px-2.5 py-1 rounded-lg text-xs text-foreground-muted hover:text-foreground border border-border hover:border-border-hover transition-colors"
                >
                  <Copy className="h-3 w-3" />
                  {t("copyToMyStyles")}
                </button>
              )}
            </div>
            <StyleSlidePreview html={ws.previewHtml} loading={ws.previewLoading} commentable />
          </div>
        ) : ws.view.mode === "create" ? (
          /* ── New style: the chat is open; the style appears once the agent saves it ── */
          <div className="flex-1 flex items-center justify-center">
            <div className="text-center">
              <Sparkles className="h-12 w-12 text-foreground/20 mx-auto mb-4" />
              <h2 className="text-sm font-semibold mb-1">{t("createWithAI")}</h2>
              <p className="text-xs text-foreground-muted mb-4">{t("newStyleHint")}</p>
              {!chatOpen && (
                <button
                  onClick={() => setChatOpen(true)}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium text-here-text hover:text-brand-teal-bright border border-brand-teal/25 hover:border-brand-teal/40 bg-brand-teal/[0.06] hover:bg-brand-teal/[0.1] transition-colors"
                >
                  <MessageSquare className="h-3 w-3" />
                  {t("openChat")}
                </button>
              )}
              <div>
                <button
                  onClick={ws.navigateToList}
                  className="mt-4 px-3 py-1.5 text-xs rounded-lg border border-border hover:bg-foreground/[0.04] transition-colors"
                >
                  ← {t("backToStyles")}
                </button>
              </div>
            </div>
          </div>
        ) : (
          /* ── Style grid ── */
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
              {/* User styles */}
              <section>
                <h2 className="text-xs font-semibold text-foreground-muted uppercase tracking-wider mb-4">{t("myStyles")}</h2>
                <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-4 gap-4">
                  {userStyles.map(style => (
                    <StyleListCard
                      key={style.name}
                      style={style}
                      onPreview={ws.navigateToStyle}
                      onDelete={name => setDeleteConfirm(name)}
                      onExport={handleExport}
                      onRename={name => { setInlineRename(name); setInlineRenameValue(name); setInlineRenameError("") }}
                      isRenaming={inlineRename === style.name}
                      renameValue={inlineRenameValue}
                      renameError={inlineRename === style.name ? inlineRenameError : ""}
                      onRenameChange={v => { setInlineRenameValue(v); setInlineRenameError("") }}
                      onRenameSubmit={handleInlineRenameSubmit}
                      onRenameCancel={() => { setInlineRename(null); setInlineRenameError("") }}
                    />
                  ))}
                  {/* Create with AI card + Import link */}
                  <div className="flex flex-col">
                    <button
                      className="aspect-[16/10] rounded-xl border-2 border-dashed border-border hover:border-brand-teal/30 bg-transparent hover:bg-brand-teal/[0.03] flex flex-col items-center justify-center gap-2 transition-all duration-200 cursor-pointer group"
                      onClick={handleCreateStyle}
                    >
                      <Sparkles className="h-6 w-6 text-foreground/30 group-hover:text-foreground/60 transition-colors duration-200" />
                      <span className="text-xs text-foreground-muted group-hover:text-foreground-secondary font-medium transition-colors duration-200">{t("createWithAI")}</span>
                    </button>
                    <button
                      className="mt-2 py-1.5 text-xs text-foreground-muted hover:text-foreground-secondary transition-colors text-center"
                      onClick={() => fileInputRef.current?.click()}
                    >
                      {t("importStyle")}
                    </button>
                  </div>
                  <input
                    ref={fileInputRef}
                    type="file"
                    accept=".html,.htm"
                    className="hidden"
                    onChange={e => {
                      const file = e.target.files?.[0]
                      if (file) handleImport(file)
                      e.target.value = ""
                    }}
                  />
                </div>
              </section>

              {/* Standard styles: the organisation's and the built-in ones */}
              <section>
                <div className="flex items-center justify-between mb-4">
                  <h2 className="text-xs font-semibold text-foreground-muted uppercase tracking-wider">{t("standardStyles")}</h2>
                  <ShowHiddenToggle count={hiddenCount} on={hiding.showHidden} onChange={hiding.setShowHidden} />
                </div>
                <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-4 gap-4">
                  {shownStandard.map(style => (
                    <StyleListCard
                      key={style.name}
                      style={style}
                      onPreview={ws.navigateToStyle}
                      onToggleHidden={() => hiding.setHidden(style.name, !style.hidden)}
                      hideDisabled={!style.hidden && !canHide(styles, style)}
                    />
                  ))}
                </div>
              </section>
            </div>
            )}
          </div>
        )}
        </div>

        {/* Style Chat Panel (side panel). One element for both views, so a new style's
            chat stays the same session when its first save moves the workspace to it. */}
        {(ws.view.mode === "create" || (ws.view.mode === "preview" && isUserStyle)) && (
          <StyleChatShell
            open={chatOpen}
            onClose={() => setChatOpen(false)}
            styleId={ws.styleName ?? ""}
            styleName={ws.styleName ?? ""}
            onStyleWritten={() => ws.refreshPreview()}
            onLoadingChange={setStyleAgentBusy}
            onStyleSaved={async (saved) => {
              const name = saved.filename.replace(/\.html$/i, "")
              // A new style's first save names it: open its preview with this chat. Read the
              // live hash, because the stream keeps the callback of the render that sent.
              if (parseHash(window.location.hash).mode === "create") {
                setSessionStyle(name)
                ws.navigateToStyle(name)
              }
              showToast(t("styleSaved", { title: saved.title ?? name }), "success")
              await refreshStyles()
            }}
          />
        )}
      </div>

      {/* Delete confirmation dialog */}
      <ConfirmDialog
        open={!!deleteConfirm}
        onOpenChange={(open) => { if (!open) setDeleteConfirm(null) }}
        title={t("deleteStyleTitle")}
        description={<>{t.rich("deleteDescription", { name: () => <span className="font-medium text-foreground">{deleteConfirm}</span> })}</>}
        confirmLabel={tCommon("delete")}
        variant="destructive"
        onConfirm={() => deleteConfirm && handleDelete(deleteConfirm)}
      />

      {/* Toast notification */}
      {toast && (
        <div className={`fixed bottom-6 left-1/2 -translate-x-1/2 z-50 px-4 py-2.5 rounded-lg text-sm font-medium shadow-lg animate-in fade-in slide-in-from-bottom-2 duration-200 ${
          toast.type === "error" ? "bg-danger/20 text-danger-text border border-danger/20" : "bg-foreground/20 text-foreground border border-foreground/20"
        }`}>
          {toast.message}
        </div>
      )}
    </AppShell>
    </ReviewProvider>
  )
}

/** The comment tool's toggle in the preview header, while the tool is available. */
function PreviewCommentButton() {
  const review = useReview()
  if (!review?.enabled) return null
  return <ReviewToolButton on={review.toolOn} onClick={review.toggleTool} />
}

/** Style card for the /styles list page. */
function StyleListCard({ style, onPreview, onToggleHidden, hideDisabled, onDelete, onExport, onRename, isRenaming, renameValue, renameError, onRenameChange, onRenameSubmit, onRenameCancel }: {
  style: StyleEntry
  onPreview: (name: string) => void
  /** Standard styles only: hide or show this style. */
  onToggleHidden?: () => void
  hideDisabled?: boolean
  onDelete?: (name: string) => void
  onExport?: (name: string) => void
  onRename?: (name: string) => void
  isRenaming?: boolean
  renameValue?: string
  renameError?: string
  onRenameChange?: (v: string) => void
  onRenameSubmit?: () => void
  onRenameCancel?: () => void
}) {
  const t = useTranslations("stylesPage")
  const tCommon = useTranslations("common")
  const cardRef = useRef<HTMLDivElement>(null)
  const [scale, setScale] = useState(0.15)

  useEffect(() => {
    const el = cardRef.current
    if (!el) return
    const ro = new ResizeObserver(([entry]) => setScale(entry.contentRect.width / 1920))
    ro.observe(el)
    return () => ro.disconnect()
  }, [])

  const coverDoc = useMemo(() => style.html ? buildCoverDoc(style.html) : "", [style.html])

  return (
    <div
      ref={cardRef}
      className={`group relative rounded-xl overflow-hidden border border-border bg-foreground/[0.02] hover:border-border-hover transition-all duration-200 cursor-pointer ${style.hidden ? "opacity-50" : ""}`}
      onClick={() => onPreview(style.name)}
    >
      {/* Cover preview */}
      <div className="relative overflow-hidden bg-black/20" style={{ height: 1080 * scale }}>
        {coverDoc ? (
          <iframe
            srcDoc={coverDoc}
            className="pointer-events-none"
            style={{ width: 1920, height: 1080, transform: `scale(${scale})`, transformOrigin: "top left", border: "none" }}
            tabIndex={-1}
            sandbox="allow-same-origin"
            title={style.name}
          />
        ) : (
          <div className="absolute inset-0 flex items-center justify-center">
            <Palette className="h-8 w-8 text-foreground/10" />
          </div>
        )}
      </div>

      {/* Info bar */}
      <div className="px-3 py-2.5 border-t border-border">
        <div className="flex items-center justify-between">
          <span className="text-sm font-medium truncate flex-1 min-w-0">
            {isRenaming ? (
              <span className="flex flex-col" onClick={e => e.stopPropagation()}>
                <input
                  autoFocus
                  value={renameValue}
                  onChange={e => onRenameChange?.(e.target.value)}
                  onBlur={onRenameSubmit}
                  onKeyDown={e => { if (e.key === "Enter") { e.preventDefault(); onRenameSubmit?.() } if (e.key === "Escape") onRenameCancel?.() }}
                  className={`w-full text-sm font-medium bg-foreground/[0.06] rounded px-1.5 py-0.5 -ml-1.5 outline-none ring-1 transition-colors ${renameError ? "ring-danger-text/60" : "ring-brand-teal/40 focus:ring-brand-teal/60"}`}
                />
                {renameError && <span className="text-[11px] text-danger-text mt-0.5">{renameError}</span>}
              </span>
            ) : (
              <span
                className="group/name inline-flex items-center gap-1 cursor-text rounded px-1.5 py-0.5 -ml-1.5 hover:bg-foreground/[0.04] transition-colors"
                onClick={e => { if (onRename) { e.stopPropagation(); onRename(style.name) } }}
              >
                {style.name}
                {style.default && (
                  <span className="shrink-0 rounded bg-foreground/[0.06] px-1 text-[11px] text-foreground-muted">{tCommon("defaultBadge")}</span>
                )}
                {onRename && <Pencil className="h-3 w-3 text-foreground-muted/0 group-hover/name:text-foreground-muted transition-colors shrink-0" />}
              </span>
            )}
          </span>
          <div className="flex items-center gap-0.5 shrink-0">
            {onToggleHidden && (
              <HideButton
                name={style.name}
                hidden={style.hidden}
                disabled={hideDisabled}
                onToggle={onToggleHidden}
                className={style.hidden ? "" : "opacity-0 group-hover:opacity-100 focus-visible:opacity-100"}
              />
            )}
            {onExport && (
              <button
                onClick={e => { e.stopPropagation(); onExport(style.name) }}
                className="p-1 rounded text-foreground-muted hover:text-foreground opacity-0 group-hover:opacity-100 transition-opacity duration-150"
                aria-label={t("exportAria", { name: style.name })}
              >
                <Download className="h-3.5 w-3.5" />
              </button>
            )}
            {onDelete && (
              <button
                onClick={e => { e.stopPropagation(); onDelete(style.name) }}
                className="p-1 rounded text-foreground-muted hover:text-danger-text opacity-0 group-hover:opacity-100 transition-opacity duration-150"
                aria-label={t("deleteAria", { name: style.name })}
              >
                <Trash2 className="h-3.5 w-3.5" />
              </button>
            )}
          </div>
        </div>
        {style.kind === "user" && !isRenaming && (
          <span className="text-[11px] text-foreground-secondary font-medium mt-0.5 block">{t("custom")}</span>
        )}
        {style.kind === "user" && style.shadows?.includes("org") && (
          <p className="text-xs text-foreground-muted mt-1">{t("shadowsStandard")}</p>
        )}
      </div>
    </div>
  )
}

/** ⋯ menu for preview header (Export / Delete). */
function PreviewMoreMenu({ onExport, onDelete }: { onExport: () => void; onDelete: () => void }) {
  const t = useTranslations("stylesPage")
  const tCommon = useTranslations("common")
  const [open, setOpen] = useState(false)
  return (
    <div className="relative">
      <button
        onClick={() => setOpen(!open)}
        className="p-1 rounded text-foreground-muted hover:text-foreground transition-colors"
        aria-label={t("moreActions")}
      >
        <MoreHorizontal className="h-4 w-4" />
      </button>
      {open && (
        <>
          <div className="fixed inset-0 z-40" onClick={() => setOpen(false)} />
          <div className="absolute right-0 top-full mt-1 z-50 min-w-[140px] py-1 rounded-lg border border-border-hover bg-popover shadow-[var(--shadow-lift)] backdrop-blur-xl">
            <button
              onClick={() => { setOpen(false); onExport() }}
              className="w-full px-3 py-2 text-left text-sm text-foreground/70 hover:text-foreground hover:bg-foreground/[0.06] transition-colors flex items-center gap-2"
            >
              <Download className="h-3.5 w-3.5" /> {t("export")}
            </button>
            <button
              onClick={() => { setOpen(false); onDelete() }}
              className="w-full px-3 py-2 text-left text-sm text-foreground/70 hover:text-danger-text hover:bg-danger/10 transition-colors flex items-center gap-2"
            >
              <Trash2 className="h-3.5 w-3.5" /> {tCommon("delete")}
            </button>
          </div>
        </>
      )}
    </div>
  )
}
