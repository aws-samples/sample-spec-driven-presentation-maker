// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * The outline's store: the one owner of the outline being edited, wherever the panel is drawn.
 * It sits at the surface's root (inside its NoticeProvider), so edits stay while the reader
 * switches tabs; a new `deckId` starts it again.
 *
 * - `outline` is the deck's last reading. Without edits the document follows it; with edits
 *   it waits (design §6.1). The reducer is `editor.ts`; the document's edits are `edits.ts`.
 * - Editing needs both `saveOutline` and `tellChat`: without them the store is read-only.
 * - "Polish the wording" is kept through `storage` (key `sdpm-outline-polish`).
 * - `send()` saves, then tells the chat (design §6.11): `saveOutline(text, base)`; on failure
 *   an error notice and the edit stays. Then the edit counts as saved, the message is built
 *   (`buildOutlineEditMessage`) and passed with `tellChat` (no `onTurnFailed`: a failed turn
 *   is the chat's to show). A refusal keeps the file saved and offers to pass the same message
 *   again; `sent` says so, `handed` says it was passed and offers to pass it again for 20 s.
 * - Deleting a slide or a chapter shows a notice with Undo (6 s). What is done is also put in
 *   `announcement`, for the panel's live region.
 */

"use client"

import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react"
import type { ReactNode } from "react"
import { useTranslations } from "next-intl"
import type { ChatMessage, DeckPorts } from "@/deck-surface/ports"
import { guardedStorage } from "@/deck-surface/state/storage"
import { useNotice, type Notify } from "@/deck-surface/ui/Notice"
import { chapterGroups, preamble, type ChapterGroup } from "./chapters"
import { outlineProblems, type Problem } from "./checks"
import {
  appendSection, deleteSection as removeSection, deleteSlide as removeSlide, insertAfter, insertAtChapterEnd,
  moveSlideInDocument, nudgeSlide as nudge, replaceNode, setPreamble as writePreamble, setSlideSlug as writeSlug, slideCopy,
  type SlideDropTarget,
} from "./edits"
import { currentText, editorDiff, editorReducer, initEditor, type EditorAction, type EditorState } from "./editor"
import { buildOutlineEditMessage, type OutlineMessageCatalog } from "./outlineEditMessage"
import {
  getDeckName, newSection, newSlide, nextPlaceholderSlug, setDeckName as writeDeckName, setSectionTitle as writeSectionTitle,
  setSlideMessage as writeMessage, setSubItemText, type OutlineDocument, type SlideNode,
} from "./outlineDocument"
import type { SubItemKey } from "./outlineParser"
import type { DiffOp, DiffStats } from "./unifiedDiff"

export const POLISH_KEY = "sdpm-outline-polish"
export const UNDO_NOTICE_MS = 6000
export const HANDED_NOTICE_MS = 20000
/** The live region is emptied first, so that the same words are read again. */
const ANNOUNCE_DELAY_MS = 20

export type OutlinePorts = Pick<DeckPorts, "saveOutline" | "tellChat" | "storage">

/** Why `send()` would do nothing now; null when it would send. */
export type SendBlock = "readOnly" | "sending" | "clean" | "busy" | "empty"

export interface OutlineContextValue {
  deckId: string | null
  doc: OutlineDocument
  /** The text last saved (or read without edits). */
  base: string
  latestSeen: string
  currentText: string
  dirty: boolean
  /** The lines changed since `base`. */
  operations: DiffOp[]
  stats: DiffStats
  canUndo: boolean
  canRedo: boolean
  slides: SlideNode[]
  groups: ChapterGroup[]
  /** By slide or chapter id, the preamble's under `PREAMBLE` (`outlineProblems`); what has none is not there. */
  problems: Map<string, Problem[]>
  deckName: string
  preamble: string
  /** Both `saveOutline` and `tellChat` were passed. */
  canEdit: boolean
  busy: boolean
  sending: boolean
  sendBlock: SendBlock | null
  polish: boolean
  setPolish(on: boolean): void
  /** The selected slide: the one chosen while it exists, else the first. */
  selectedId: string | null
  select(id: string | null): void
  /** The last thing done, for a live region. */
  announcement: string
  announce(text: string): void

  /** History: a field's typing is one step, from `snapshot()` when it is entered to `commit(before)` when it is left. */
  snapshot(): OutlineDocument
  commit(before: OutlineDocument): void
  restore(before: OutlineDocument): void
  undo(): boolean
  redo(): boolean
  discard(): void

  // Typing (no history step of their own).
  setDeckName(value: string): void
  setPreamble(value: string): void
  setSectionTitle(id: string, value: string): void
  setSlideMessage(id: string, value: string): void
  setSlideSlug(id: string, slug: string): void
  setSubItem(id: string, key: SubItemKey, value: string): void

  // One history step each. Those that make a node return its id ("" when nothing was made).
  addSlide(sectionId: string): string
  duplicateSlide(id: string): string
  /** `onUndo(id)` runs after the notice's Undo brought the slide back (to give it focus). */
  deleteSlide(id: string, onUndo?: (id: string) => void): void
  addSection(): string
  deleteSection(id: string, onUndo?: (id: string) => void): void
  nudgeSlide(id: string, direction: -1 | 1): boolean
  moveSlide(id: string, target: SlideDropTarget): boolean

  send(): Promise<void>
  /** The panel says when a row's drag starts and stops. */
  setDragging(on: boolean): void
}

const OutlineContext = createContext<OutlineContextValue | null>(null)

/** The outline's store; null outside an OutlineProvider. */
export function useOutline(): OutlineContextValue | null {
  return useContext(OutlineContext)
}

export interface OutlineProviderProps {
  deckId: string | null
  /** The deck's outline as last read; null when there is none. */
  outline: string | null
  ports: OutlinePorts
  agentBusy: boolean
  /** Called when the outline starts or stops having unsent edits. */
  onDirtyChange?(dirty: boolean): void
  /** Called when a row starts or stops being dragged. */
  onDraggingChange?(dragging: boolean): void
  children: ReactNode
}

type Translate = ReturnType<typeof useTranslations<"deckSurface.outline">>

const slidesOf = (doc: OutlineDocument) => doc.nodes.filter((node): node is SlideNode => node.type === "slide")

function catalogOf(t: Translate): OutlineMessageCatalog {
  return {
    edited: t("messageEdited"),
    largeEdit: (count) => t("messageLargeEdit", { count }),
    placeholderSlugs: (slugs) => t("messagePlaceholderSlugs", { slugs }),
    polish: t("messagePolish"),
    overwritten: t("messageOverwritten"),
    display: (added, deleted) => t("messageDisplay", { added, deleted }),
  }
}

function failure(t: Translate, what: string, error: unknown): string {
  const reason = error instanceof Error ? error.message : String(error ?? "")
  return reason ? t("failure", { what, reason }) : what
}

interface Teller {
  tellChat: NonNullable<DeckPorts["tellChat"]>
  notify: Notify
  t: Translate
  announce(text: string): void
}

/** Pass the message to the chat and say how it went; a refusal or a hand-over offers to pass the same message again. */
async function tell(message: ChatMessage, teller: Teller): Promise<void> {
  const { tellChat, notify, t, announce } = teller
  const again = { label: t("passAgain"), run: () => { void tell(message, teller) } }
  let delivery
  try {
    delivery = await tellChat(message)
  } catch (error) {
    notify({ kind: "error", text: failure(t, t("savedNotPassed"), error), action: again })
    return
  }
  if (delivery === "sent") {
    notify({ kind: "success", text: t("sent") })
    announce(t("sentAnnouncement"))
  } else {
    notify({ kind: "info", text: t("savedAndHanded"), action: again, duration: HANDED_NOTICE_MS })
    announce(t("savedAndHanded"))
  }
}

export function OutlineProvider({ deckId, outline, ports, agentBusy, onDirtyChange, onDraggingChange, children }: OutlineProviderProps) {
  const t = useTranslations("deckSurface.outline")
  const notify = useNotice()
  // One guarded storage per port (state, not a memo: the memory of a surface without a port must not be dropped).
  const [held, setHeld] = useState(() => ({ port: ports.storage, store: guardedStorage(ports.storage) }))
  if (held.port !== ports.storage) setHeld({ port: ports.storage, store: guardedStorage(ports.storage) })
  const store = held.store

  const [core, setCore] = useState<EditorState>(() => initEditor(deckId, outline ?? ""))
  const coreRef = useRef(core)
  const [selected, setSelected] = useState<string | null>(null)
  const [polish, setPolishState] = useState(() => store.get(POLISH_KEY) !== "false")
  const [sending, setSending] = useState(false)
  const sendingRef = useRef(false)
  const [announcement, setAnnouncement] = useState("")
  const announceTimer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined)
  const saveError = useRef<(() => void) | null>(null)

  const canEdit = !!ports.saveOutline && !!ports.tellChat
  // Latest props for callbacks that outlive a render (saves, notices, timers).
  const live = useRef({ ports, notify, t, store, polish, canEdit, agentBusy, onDirtyChange, onDraggingChange })
  useEffect(() => { live.current = { ports, notify, t, store, polish, canEdit, agentBusy, onDirtyChange, onDraggingChange } })
  const dragging = useRef(false)
  const setDragging = useCallback((on: boolean) => {
    if (dragging.current === on) return
    dragging.current = on
    live.current.onDraggingChange?.(on)
  }, [])

  /** Apply an action at once (coreRef is always current) and draw it. */
  const apply = useCallback((action: EditorAction) => {
    const prev = coreRef.current
    const next = editorReducer(prev, action)
    if (next === prev) return false
    coreRef.current = next
    setCore(next)
    return true
  }, [])

  // A new reading of the deck; another deck starts everything again (design §2.2).
  useEffect(() => {
    if (coreRef.current.deckId !== deckId) {
      apply({ type: "reset", deckId, text: outline ?? "" })
      setSelected(null)
      saveError.current?.()
      saveError.current = null
      return
    }
    apply({ type: "sync", latest: outline ?? "" })
  }, [deckId, outline, apply])

  const announce = useCallback((text: string) => {
    setAnnouncement("")
    clearTimeout(announceTimer.current)
    announceTimer.current = setTimeout(() => setAnnouncement(text), ANNOUNCE_DELAY_MS)
  }, [])
  useEffect(() => () => clearTimeout(announceTimer.current), [])

  /* ── Derived ── */
  const text = useMemo(() => currentText(core), [core])
  const dirty = text !== core.base
  const { operations, stats } = useMemo(() => editorDiff(core), [core])
  const slides = useMemo(() => slidesOf(core.doc), [core.doc])
  const groups = useMemo(() => chapterGroups(core.doc), [core.doc])
  const problems = useMemo(() => outlineProblems(core.doc), [core.doc])
  const selectedId = selected && slides.some((slide) => slide.id === selected) ? selected : (slides[0]?.id ?? null)
  const sendBlock: SendBlock | null = !canEdit ? "readOnly"
    : sending ? "sending"
      : !dirty ? "clean"
        : agentBusy ? "busy"
          : text.trim() === "" ? "empty"
            : null

  const reported = useRef(false)
  useEffect(() => {
    if (reported.current === dirty) return
    reported.current = dirty
    live.current.onDirtyChange?.(dirty)
  }, [dirty])

  const setPolish = useCallback((on: boolean) => {
    live.current.store.set(POLISH_KEY, String(on))
    setPolishState(on)
  }, [])

  /* ── Edits ── */
  const edit = useCallback((update: (doc: OutlineDocument) => OutlineDocument, record: boolean) => (
    live.current.canEdit ? apply({ type: "edit", update, record }) : false
  ), [apply])
  const onSlide = useCallback((id: string, update: (node: SlideNode) => SlideNode) => {
    edit((doc) => replaceNode(doc, id, (node) => (node.type === "slide" ? update(node) : node)), false)
  }, [edit])

  const snapshot = useCallback(() => coreRef.current.doc, [])
  const commit = useCallback((before: OutlineDocument) => { apply({ type: "commit", before }) }, [apply])
  const restore = useCallback((before: OutlineDocument) => { apply({ type: "restore", before }) }, [apply])
  const undo = useCallback(() => {
    const done = apply({ type: "undo" })
    if (done) announce(live.current.t("undoAnnouncement"))
    return done
  }, [apply, announce])
  const redo = useCallback(() => {
    const done = apply({ type: "redo" })
    if (done) announce(live.current.t("redoAnnouncement"))
    return done
  }, [apply, announce])
  const discard = useCallback(() => {
    if (apply({ type: "discard" })) announce(live.current.t("discardedAnnouncement"))
  }, [apply, announce])

  const setDeckName = useCallback((value: string) => { edit((doc) => writeDeckName(doc, value), false) }, [edit])
  const setPreamble = useCallback((value: string) => { edit((doc) => writePreamble(doc, value), false) }, [edit])
  const setSectionTitle = useCallback((id: string, value: string) => {
    edit((doc) => replaceNode(doc, id, (node) => (node.type === "section" ? writeSectionTitle(node, value) : node)), false)
  }, [edit])
  const setSlideMessage = useCallback((id: string, value: string) => onSlide(id, (node) => writeMessage(node, value)), [onSlide])
  const setSlideSlug = useCallback((id: string, slug: string) => onSlide(id, (node) => writeSlug(node, slug)), [onSlide])
  const setSubItem = useCallback((id: string, key: SubItemKey, value: string) => onSlide(id, (node) => setSubItemText(node, key, value)), [onSlide])

  const addSlide = useCallback((sectionId: string) => {
    const slide = newSlide(nextPlaceholderSlug(coreRef.current.doc))
    if (!edit((doc) => insertAtChapterEnd(doc, sectionId, slide), true)) return ""
    setSelected(slide.id)
    announce(live.current.t("slideAddedAnnouncement"))
    return slide.id
  }, [edit, announce])

  const duplicateSlide = useCallback((id: string) => {
    const doc = coreRef.current.doc
    const source = slidesOf(doc).find((slide) => slide.id === id)
    if (!source) return ""
    const copy = slideCopy(doc, source)
    if (!edit((current) => insertAfter(current, id, copy), true)) return ""
    setSelected(copy.id)
    announce(live.current.t("slideDuplicatedAnnouncement"))
    return copy.id
  }, [edit, announce])

  const deleteSlide = useCallback((id: string, onUndo?: (id: string) => void) => {
    const all = slidesOf(coreRef.current.doc)
    const index = all.findIndex((slide) => slide.id === id)
    if (index < 0 || !edit((doc) => removeSlide(doc, id), true)) return
    const slide = all[index]
    const next = all[index + 1] ?? all[index - 1]
    setSelected(next?.id ?? null)
    const { t: tr, notify: show } = live.current
    const title = slide.message || slide.slug
    announce(tr("slideDeletedAnnouncement", { title, count: all.length - 1 }))
    show({
      kind: "info",
      text: tr("slideDeleted", { title }),
      duration: UNDO_NOTICE_MS,
      action: { label: tr("undo"), run: () => { if (undo()) { setSelected(id); onUndo?.(id) } } },
    })
  }, [edit, announce, undo])

  const addSection = useCallback(() => {
    const section = newSection()
    if (!edit((doc) => appendSection(doc, section), true)) return ""
    announce(live.current.t("chapterAddedAnnouncement"))
    return section.id
  }, [edit, announce])

  const deleteSection = useCallback((id: string, onUndo?: (id: string) => void) => {
    const section = coreRef.current.doc.nodes.find((node) => node.id === id && node.type === "section")
    if (!section || section.type !== "section" || !edit((doc) => removeSection(doc, id), true)) return
    const { t: tr, notify: show } = live.current
    announce(tr("chapterDeletedAnnouncement", { title: section.title }))
    show({
      kind: "info",
      text: tr("chapterDeleted", { title: section.title }),
      duration: UNDO_NOTICE_MS,
      action: { label: tr("undo"), run: () => { if (undo()) onUndo?.(id) } },
    })
  }, [edit, announce, undo])

  const moved = useCallback((id: string, update: (doc: OutlineDocument) => OutlineDocument) => {
    if (!edit(update, true)) return false
    const number = slidesOf(coreRef.current.doc).findIndex((slide) => slide.id === id) + 1
    announce(live.current.t("slideMovedAnnouncement", { number }))
    return true
  }, [edit, announce])
  const nudgeSlide = useCallback((id: string, direction: -1 | 1) => moved(id, (doc) => nudge(doc, id, direction)), [moved])
  const moveSlide = useCallback((id: string, target: SlideDropTarget) => moved(id, (doc) => moveSlideInDocument(doc, id, target)), [moved])

  /* ── Send: save, then tell the chat ── */
  const send = useCallback(async () => {
    const { ports: port, t: tr, notify: show, polish: polished, canEdit: editable, agentBusy: busy } = live.current
    const state = coreRef.current
    const body = currentText(state)
    if (!editable || !port.saveOutline || !port.tellChat || sendingRef.current || busy) return
    if (body === state.base || body.trim() === "") return
    sendingRef.current = true
    setSending(true)
    try {
      let replaced: boolean
      try {
        replaced = (await port.saveOutline(body, state.base)).replaced
      } catch (error) {
        saveError.current?.()
        saveError.current = show({ kind: "error", text: failure(tr, tr("saveFailed"), error), onClose: () => { saveError.current = null } })
        return
      }
      // A save that worked takes away the notice of one that did not.
      saveError.current?.()
      // Another deck opened while the save went on: its chat is not told about this one.
      if (coreRef.current.deckId !== state.deckId) return
      const message = buildOutlineEditMessage({
        base: state.base, text: body, latestSeen: state.latestSeen, polish: polished, replaced, catalog: catalogOf(tr),
      })
      apply({ type: "markSaved", text: body })
      await tell({ text: message.body, display: message.displayContent }, { tellChat: port.tellChat, notify: show, t: tr, announce })
    } finally {
      sendingRef.current = false
      setSending(false)
    }
  }, [apply, announce])

  const value = useMemo<OutlineContextValue>(() => ({
    deckId: core.deckId, doc: core.doc, base: core.base, latestSeen: core.latestSeen, currentText: text, dirty, operations, stats,
    canUndo: core.past.length > 0, canRedo: core.future.length > 0,
    slides, groups, problems, deckName: getDeckName(core.doc) ?? "", preamble: preamble(core.doc),
    canEdit, busy: agentBusy, sending, sendBlock, polish, setPolish, selectedId, select: setSelected, announcement, announce,
    snapshot, commit, restore, undo, redo, discard,
    setDeckName, setPreamble, setSectionTitle, setSlideMessage, setSlideSlug, setSubItem,
    addSlide, duplicateSlide, deleteSlide, addSection, deleteSection, nudgeSlide, moveSlide, send, setDragging,
  }), [
    core, text, dirty, operations, stats, slides, groups, problems, canEdit, agentBusy, sending, sendBlock, polish, setPolish,
    selectedId, announcement, announce, snapshot, commit, restore, undo, redo, discard,
    setDeckName, setPreamble, setSectionTitle, setSlideMessage, setSlideSlug, setSubItem,
    addSlide, duplicateSlide, deleteSlide, addSection, deleteSection, nudgeSlide, moveSlide, send, setDragging,
  ])

  return <OutlineContext.Provider value={value}>{children}</OutlineContext.Provider>
}
