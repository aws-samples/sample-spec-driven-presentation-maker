// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * ChatInput — Reusable chat input area with textarea, Send/Stop, PlusMenu, attachments.
 *
 * Extracted from ChatPanel.tsx. Handles:
 * - Textarea that grows with its content (react-textarea-autosize, 1–5 rows) and IME-safe composition
 * - Send and Stop buttons (Stop replaces Send while loading, unless `canSendWhileLoading`)
 * - PlusMenu (file attach + snippet)
 * - AttachmentPreview + SnippetInput
 * - FileDropZone wrapper
 * - ⌘+Enter / Enter send preference
 *
 * Does NOT handle: @mentions, Options panel (deck-specific). Use `children` slot for those.
 */

"use client"

import { useRef, useState, useCallback, useEffect, useId, forwardRef, useImperativeHandle, FormEvent, KeyboardEvent, ReactNode } from "react"
import TextareaAutosize from "react-textarea-autosize"
import { useCompositionSafe } from "@/hooks/useCompositionSafe"
import { useIsMobile } from "@/hooks/UseMobile"
import { useSlashPicker } from "@/hooks/useSlashPicker"
import type { PickerItem, TokenMatch } from "@/lib/slashToken"
import { uploadFile, validateFile, canAddMoreFiles, UploadedFile } from "@/services/uploadService"
import { PlusMenu } from "./PlusMenu"
import { AttachmentPreview, Attachment, SnippetAttachment } from "./AttachmentPreview"
import { FileDropZone } from "./FileDropZone"
import { SnippetInput } from "./SnippetInput"
import { Send, Square } from "lucide-react"
import { toast } from "sonner"
import { useTranslations } from "next-intl"
import { SlashPickerPopup, slashOptionId } from "./SlashPickerPopup"
import { SlashTokenReflection } from "./SlashTokenReflection"

export interface ChatInputProps {
  /**
   * Called with the final message text, uploaded files, snippets, and attachment metadata.
   * Return (or resolve to) `false` to keep the input, attachments and snippets (e.g. the send failed).
   */
  onSend: (text: string, uploadedFiles: UploadedFile[], snippets: { label: string; text: string }[], attachments: { fileName: string; fileType: string }[]) => void | false | Promise<void | false>
  isLoading: boolean
  onStop: () => void
  /**
   * While loading, still offer Send next to Stop (Cloud: a message sent while the agent
   * works is a steer). Without it, Stop replaces Send while loading.
   */
  canSendWhileLoading?: boolean
  disabled?: boolean
  placeholder?: string
  /** idToken for file upload. */
  idToken?: string
  /** Session ID for file upload context. */
  sessionId?: string
  /** Deck ID for file upload context. */
  deckId?: string
  /** Slot for additional UI above the textarea row (e.g., Options panel). */
  children?: ReactNode
  /** Rendered first inside the input box, above attachments (e.g. the review draft bar). */
  topSlot?: ReactNode
  /**
   * Replaces the icon send button with a labelled one that can send an empty input
   * (the caller has something else to send); `blocked` disables it, and so does
   * `canSend` returning false for the current input.
   */
  sendOverride?: { label: string; blocked: boolean; canSend?: (input: string) => boolean }
  /** Opens the Local-only kiro session picker. */
  onContinueFromSession?: () => void
  /** Disabled once this chat already has messages. */
  continueFromSessionDisabled?: boolean
  /** Called on every input change (e.g., for @mention detection). */
  onInputChange?: (value: string) => void
  /** Template/style candidates. Omit to disable the slash picker. */
  slashItems?: PickerItem[]
  slashLoading?: boolean
  /** Called when a slash fragment opens, to lazily ensure candidates are loaded. */
  onSlashOpen?: () => void
  /** Called when the textarea receives focus, to prefetch slash candidates. */
  onTextareaFocus?: () => void
  /** Chips in the footer row, after the + menu (e.g. working style and output format). */
  footerSlot?: ReactNode
  /** `stage`: the large composer at the centre of the home screen; `sheet` (default): the chat sheet. */
  variant?: "sheet" | "stage"
  /** Focus the textarea on mount (default true). */
  autoFocus?: boolean
  /** Hide the chosen-token row (the footer chips show the choices instead). */
  hideTokenReflection?: boolean
}

export interface ChatInputHandle {
  insertAtCursor: (text: string) => void
  /** Replace the whole input (e.g. the HTML format pill); keeps focus, caret at the end. */
  replaceText: (next: string) => void
  focus: () => void
  /** Ref to the internal textarea element. */
  textareaRef: React.RefObject<HTMLTextAreaElement | null>
  /** Programmatically add files (for external drop zones). */
  addFiles: (files: File[]) => void
}

export const ChatInput = forwardRef<ChatInputHandle, ChatInputProps>(function ChatInput(
  { onSend, isLoading, onStop, canSendWhileLoading = false, disabled, placeholder, idToken, sessionId, children, topSlot, sendOverride, onContinueFromSession, continueFromSessionDisabled, onInputChange, slashItems, slashLoading, onSlashOpen, onTextareaFocus, footerSlot, variant = "sheet", autoFocus = true, hideTokenReflection = false },
  ref,
) {
  const t = useTranslations("chatInput")
  const stage = variant === "stage"
  const [input, setInput] = useState("")
  const [attachments, setAttachments] = useState<Attachment[]>([])
  const [snippetOpen, setSnippetOpen] = useState(false)
  const [snippets, setSnippets] = useState<SnippetAttachment[]>([])
  const [editingSnippetId, setEditingSnippetId] = useState<string | null>(null)
  const [landed, setLanded] = useState(false)
  const textareaRef = useRef<HTMLTextAreaElement>(null)
  const formRef = useRef<HTMLFormElement>(null)
  const landedTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null)
  const slashListboxId = `slash-listbox-${useId()}`
  const { onCompositionStart, onCompositionEnd, getIsComposing } = useCompositionSafe()
  const isMobile = useIsMobile()
  const slashEnabled = slashItems !== undefined

  const handleSlashInserted = useCallback(() => {
    if (landedTimerRef.current) clearTimeout(landedTimerRef.current)
    setLanded(true)
    landedTimerRef.current = setTimeout(() => {
      setLanded(false)
      landedTimerRef.current = null
    }, 400)
  }, [])

  // Every programmatic change goes through here so `onInputChange` mirrors the
  // textarea exactly (picker inserts, example prompts, send reset, pill toggle).
  const updateInput = useCallback((next: string) => {
    setInput(next)
    onInputChange?.(next)
  }, [onInputChange])

  const handlePromptSnippet = useCallback(({ label, text }: { label: string; text: string }) => {
    setSnippets((prev) => [...prev, { id: crypto.randomUUID(), text, label }])
  }, [])

  const picker = useSlashPicker({
    textareaRef,
    value: input,
    setValue: updateInput,
    items: slashItems ?? [],
    onInserted: handleSlashInserted,
    onPromptSnippet: handlePromptSnippet,
  })

  useEffect(() => () => {
    if (landedTimerRef.current) clearTimeout(landedTimerRef.current)
  }, [])

  useEffect(() => {
    if (slashEnabled && picker.open) onSlashOpen?.()
  }, [onSlashOpen, picker.open, slashEnabled])

  const handleFilesRef = useRef<(files: FileList) => void>(() => {})

  useImperativeHandle(ref, () => ({
    insertAtCursor(text: string) {
      const ta = textareaRef.current
      if (!ta) return
      const start = ta.selectionStart
      const end = ta.selectionEnd
      const before = input.slice(0, start)
      const after = input.slice(end)
      const next = before + text + after
      const pos = start + text.length
      updateInput(next)
      // Programmatic inserts bypass onChange, so feed the slash picker here too
      // (e.g. the empty-state hint inserts "/" to open it).
      if (slashEnabled) picker.onInputChange(next, pos)
      requestAnimationFrame(() => {
        ta.focus()
        ta.setSelectionRange(pos, pos)
      })
    },
    replaceText(next: string) {
      updateInput(next)
      picker.close()
      const ta = textareaRef.current
      if (!ta) return
      requestAnimationFrame(() => {
        ta.focus()
        ta.setSelectionRange(next.length, next.length)
      })
    },
    focus() {
      textareaRef.current?.focus()
    },
    addFiles(files: File[]) {
      const fakeList = { length: files.length, item: (i: number) => files[i], [Symbol.iterator]: files[Symbol.iterator].bind(files) } as unknown as FileList
      handleFilesRef.current(fakeList)
    },
    textareaRef,
  }), [input, picker, slashEnabled, updateInput])

  const handleFiles = useCallback((files: FileList) => {
    const currentCount = attachments.length
    for (const file of Array.from(files)) {
      if (!canAddMoreFiles(currentCount + attachments.length)) {
        toast.error(t("maxFilesError"))
        break
      }
      const error = validateFile(file)
      if (error) { toast.error(error); continue }
      const id = crypto.randomUUID()
      setAttachments((prev) => [...prev, { id, file, status: "pending" }])
    }
  }, [attachments.length])
  useEffect(() => { handleFilesRef.current = handleFiles }, [handleFiles])

  const removeAttachment = useCallback((id: string) => {
    setAttachments((prev) => prev.filter((a) => a.id !== id))
  }, [])

  const handleSnippetRequest = () => setSnippetOpen(true)

  const handleSnippetConfirm = (text: string) => {
    if (editingSnippetId) {
      setSnippets((prev) => prev.map((s) => s.id === editingSnippetId ? { ...s, text } : s))
      setEditingSnippetId(null)
    } else {
      setSnippets((prev) => [...prev, { id: crypto.randomUUID(), text }])
    }
  }

  const editSnippet = useCallback((id: string) => {
    setEditingSnippetId(id)
    setSnippetOpen(true)
  }, [])

  const removeSnippet = useCallback((id: string) => {
    setSnippets((prev) => prev.filter((s) => s.id !== id))
  }, [])

  const removeSlashToken = useCallback((match: TokenMatch) => {
    const end = input[match.end] === " " ? match.end + 1 : match.end
    const next = input.slice(0, match.start) + input.slice(end)
    updateInput(next)
    requestAnimationFrame(() => {
      textareaRef.current?.focus()
      textareaRef.current?.setSelectionRange(match.start, match.start)
    })
  }, [input, updateInput])

  const hasContent = !!input.trim() || attachments.length > 0 || snippets.length > 0
  // Loading blocks sending (and attaching) only when Send is not offered while loading.
  const sendBlocked = isLoading && !canSendWhileLoading
  const canSend = sendOverride ? !sendOverride.blocked && (sendOverride.canSend?.(input) ?? true) : hasContent

  const handleSend = async () => {
    if (!canSend || sendBlocked || disabled) return

    // Upload pending attachments
    const uploadedFiles: UploadedFile[] = []
    let uploadFailed = false
    let uploadError: string | null = null
    for (const att of attachments) {
      if (att.status === "pending") {
        try {
          setAttachments((prev) => prev.map((a) => (a.id === att.id ? { ...a, status: "uploading" as const } : a)))
          const result = await uploadFile(att.file, idToken ?? "", sessionId ?? "")
          uploadedFiles.push(result)
          setAttachments((prev) => prev.map((a) => (a.id === att.id ? { ...a, status: "completed" as const, source: result.source } : a)))
        } catch (err) {
          uploadFailed = true
          const message = err instanceof Error && err.message ? err.message : t("uploadFailed")
          uploadError = message
          setAttachments((prev) => prev.map((a) => (a.id === att.id ? { ...a, status: "failed" as const, error: message } : a)))
        }
      }
    }

    // Do not send a message that silently drops attachments the user meant
    // to include — keep input and failed attachments so they can retry.
    if (uploadFailed) {
      toast.error(uploadError ?? t("uploadFailed"))
      return
    }

    const sentSnippets = snippets.map((s) => ({ label: s.label ?? t("textSnippet"), text: s.text }))
    const sentAttachments = uploadedFiles.map((f) => ({ fileName: f.fileName, fileType: f.fileType }))

    // Await only an async onSend so a plain one keeps clearing the input in the same tick.
    const sent = onSend(input, uploadedFiles, sentSnippets, sentAttachments)
    const result = sent instanceof Promise ? await sent : sent
    if (result === false) {
      // Keep everything for a retry; files uploaded just now are uploaded again with it.
      const uploadedIds = new Set(attachments.filter((a) => a.status === "pending").map((a) => a.id))
      setAttachments((prev) => prev.map((a) => (uploadedIds.has(a.id) ? { ...a, status: "pending" as const, source: undefined } : a)))
      return
    }
    updateInput("")
    picker.close()
    setAttachments([])
    setSnippets([])
    requestAnimationFrame(() => textareaRef.current?.focus())
  }

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault()
    handleSend()
  }

  const handleKeyDown = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (getIsComposing(e)) return
    const canSendNow = canSend
    const sendWithEnter = (() => { try { return JSON.parse(localStorage.getItem("sdpm-prefs") || "{}").sendWithEnter ?? false } catch { return false } })()

    if (sendWithEnter) {
      if (e.key === "Enter" && !e.shiftKey && !e.metaKey && !e.ctrlKey && canSendNow) {
        e.preventDefault()
        handleSend()
      }
    } else {
      if (e.key === "Enter" && (e.metaKey || e.ctrlKey) && canSendNow) {
        e.preventDefault()
        handleSend()
      }
    }
  }

  return (
    <FileDropZone onFiles={handleFiles} onLongTextPaste={handleSnippetConfirm} pasteDisabled={snippetOpen} disabled={sendBlocked} className="relative">
      <SnippetInput
        open={snippetOpen}
        onClose={() => { setSnippetOpen(false); setEditingSnippetId(null) }}
        onConfirm={handleSnippetConfirm}
        initialText={editingSnippetId ? snippets.find((s) => s.id === editingSnippetId)?.text : undefined}
      />
      <div className={`motion-safe:transition-[padding] motion-safe:duration-500 ${stage ? "flex-none" : "flex-none px-3 pb-6 pt-2 safe-bottom"}`}>
        <form
          ref={formRef}
          onSubmit={handleSubmit}
          className={`border border-border bg-background-raised search-glow ${
            stage ? "rounded-2xl shadow-[var(--shadow-float)]" : "rounded-xl shadow-[var(--shadow-card)]"
          }`}
          data-chat-composer=""
          data-variant={variant}
          data-landed={landed ? "" : undefined}
        >
          {topSlot}

          <AttachmentPreview
            attachments={attachments}
            snippets={snippets}
            onRemove={removeAttachment}
            onRemoveSnippet={removeSnippet}
            onEditSnippet={editSnippet}
          />

          {slashEnabled && !hideTokenReflection && (
            <SlashTokenReflection text={input} items={slashItems} onRemove={removeSlashToken} />
          )}

          {children}

          <div className={`relative ${stage ? "px-5 pt-5" : "px-3.5 pt-3"}`}>
              <TextareaAutosize
                ref={textareaRef}
                minRows={stage ? 3 : 1}
                maxRows={stage ? 12 : 6}
                value={input}
                onChange={(e) => {
                  updateInput(e.target.value)
                  if (slashEnabled) picker.onInputChange(e.target.value, e.target.selectionStart)
                }}
                onKeyDown={(e) => {
                  if (slashEnabled && picker.onKeyDown(e, getIsComposing(e))) return
                  handleKeyDown(e)
                }}
                onSelect={slashEnabled ? picker.onSelectionChange : undefined}
                onFocus={onTextareaFocus}
                onCompositionStart={onCompositionStart}
                onCompositionEnd={onCompositionEnd}
                placeholder={placeholder ?? (isMobile ? t("placeholderMobile") : t("placeholderDesktop"))}
                aria-label={t("inputLabel")}
                aria-expanded={slashEnabled ? picker.open : undefined}
                aria-controls={slashEnabled ? slashListboxId : undefined}
                aria-activedescendant={slashEnabled && picker.open && picker.filtered[picker.activeIndex]
                  ? slashOptionId(slashListboxId, picker.activeIndex)
                  : undefined}
                className={`w-full bg-transparent resize-none py-1 focus:outline-none placeholder:text-foreground-muted caret-foreground leading-relaxed font-[inherit] tracking-[inherit] ${
                  stage ? "text-[15px]" : "text-sm"
                }`}
                autoFocus={autoFocus}
              />
          </div>

          <div className={`flex items-end gap-1.5 ${stage ? "px-3 pb-3 pt-2" : "px-2 pb-2 pt-1"}`}>
            <div className="flex min-w-0 flex-1 flex-wrap items-center gap-1.5">
              <PlusMenu
                onFilesSelected={handleFiles}
                onSnippetRequest={handleSnippetRequest}
                onContinueFromSession={onContinueFromSession}
                continueFromSessionDisabled={continueFromSessionDisabled}
                disabled={sendBlocked}
              />
              {footerSlot}
            </div>

            {isLoading && (
              <button
                type="button"
                onClick={onStop}
                title={t("stopGeneration")}
                className="flex-none w-8 h-8 rounded-lg flex items-center justify-center transition-all touch-target bg-foreground/10 hover:bg-foreground/20"
                aria-label={t("stopGeneration")}
              >
                <Square className="h-3 w-3 fill-current" />
              </button>
            )}
            {sendBlocked ? null : sendOverride ? (
              <button
                type="submit"
                disabled={!canSend}
                className="flex-none h-8 rounded-lg px-3 text-sm font-semibold whitespace-nowrap bg-human text-human-ink transition-opacity disabled:opacity-35 touch-target"
              >
                {sendOverride.label}
              </button>
            ) : (
              <button
                type="submit"
                disabled={!canSend}
                className={`flex-none flex items-center justify-center transition-all touch-target ${stage ? "w-9 h-9 rounded-xl" : "w-8 h-8 rounded-lg"}`}
                style={{
                  background: !canSend ? "transparent" : "var(--color-brand-teal)",
                  color: !canSend ? "var(--foreground-muted)" : "var(--background)",
                }}
                aria-label={t("sendMessage")}
              >
                <Send className="h-3.5 w-3.5" />
              </button>
            )}
          </div>
        </form>
      </div>
      {slashEnabled && (
        <SlashPickerPopup
          open={picker.open}
          query={picker.query}
          items={slashItems}
          filtered={picker.filtered}
          activeIndex={picker.activeIndex}
          onActiveIndexChange={(index) => picker.setActiveIndex(index)}
          onSelect={picker.select}
          onKindChange={picker.setKind}
          loading={slashLoading ?? false}
          textareaRef={textareaRef}
          anchorRef={formRef}
          listboxId={slashListboxId}
        />
      )}
    </FileDropZone>
  )
})
