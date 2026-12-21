// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * The outline tab: the deck read as chapters and claims, with the chosen slide's detail
 * beside it (design §6.11; form A of the outline mock, chapters strong, chapter colours on).
 * It draws the outline's store (`OutlineProvider`, at the surface's root) and holds only what
 * is about drawing: the drawer, the row being edited, the drag.
 *
 * - The panel is its own container: from 800 px of its width the detail is a column on the
 *   right (`clamp(240px, 100% − 640px, 440px)`: on a narrow panel, beside the chat, the detail
 *   gets only what is left over 640 px, so the claims keep one line where they fit, also in
 *   fonts whose Japanese punctuation is not trimmed, as on Linux); below
 *   800 px the same detail opens under the selected row.
 *   Both copies are drawn; the container query shows one.
 * - Keys (design §6.4) come through the surface's one listener (`state/keys`), only while focus
 *   is in the panel or on the body, and `preventDefault` only for a key that did something.
 *   ⌘S sends from inside a field too; the other keys are not taken inside a field. ⌫ deletes
 *   only the row that has the focus (the row or one of its buttons).
 * - A drag from a row's grip (`ui/pointerDrag`): the rows' boxes are taken when it starts,
 *   `rowDrag.dropTarget` says where it lands, and the move is one edit on drop (nothing moves
 *   while dragging). The list scrolls near its top and bottom edges. Esc cancels.
 * - Without the ports to edit (`canEdit` false) everything can be read and selected; no field,
 *   no edit control and no send is drawn.
 * - With a check (`check`, the deck viewer's), the top row has its badge and "Outline looks
 *   good" (`CheckFindings.tsx`); a row named by a finding is marked, and the detail lists them.
 */

"use client"

import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react"
import { Code2, Plus, Redo2, Send, Undo2 } from "lucide-react"
import { useTranslations } from "next-intl"
import type { DeckPorts, SpecCheck } from "@/deck-surface/ports"
import { measure, play, type FlipSnapshot } from "@/deck-surface/ui/flip"
import type { DragPoint } from "@/deck-surface/ui/pointerDrag"
import { useSurfaceKeys } from "@/deck-surface/state/keys"
import { CHAPTER_CLASSES, chapterColour, type ChapterGroup } from "./chapters"
import { ChapterHeader } from "./ChapterHeader"
import { PREAMBLE } from "./checks"
import { CheckBadge, CheckList, ProceedButton } from "./CheckFindings"
import { findingsBySlug, groupFindings } from "./findings"
import { EditableField, type FieldDone } from "./EditableField"
import { MarkdownDrawer } from "./MarkdownDrawer"
import { OutlineDetail, ProblemNote, type DetailChapter } from "./OutlineDetail"
import { OutlineRow, type RowDragHandlers } from "./OutlineRow"
import { parseOutlineDocument, serializeSlide, type SlideNode } from "./outlineDocument"
import { dropTarget, edgeScroll, type Drop, type RowBox } from "./rowDrag"
import { useOutline, type OutlineContextValue } from "./store"

/** The preamble folds past this many lines. */
export const PREAMBLE_ROWS = 3

const FIELD = "textarea, input, select, [contenteditable='true']"

interface SlideInfo { number: number; sectionId: string; chapter: DetailChapter | null }

type Pending = { kind: "row" | "reveal"; id: string } | { kind: "chapter"; id: string }

interface DragState { id: string; boxes: RowBox[]; drop: Drop | null; clientY: number; frame: number }

const sameDrop = (a: Drop | null, b: Drop | null) => JSON.stringify(a?.line ?? null) === JSON.stringify(b?.line ?? null)

function elementFor(root: HTMLElement | null, attribute: "slideId" | "sectionId", id: string, selector: string): HTMLElement | null {
  if (!root) return null
  const owner = [...root.querySelectorAll<HTMLElement>(`[data-${attribute === "slideId" ? "slide-id" : "section-id"}]`)]
    .find((element) => element.dataset[attribute] === id)
  if (!owner) return null
  return selector ? owner.querySelector<HTMLElement>(selector) : owner
}

/** Where each slide is: its number, its chapter group and the chapter's title and colour. */
function slideInfo(groups: ChapterGroup[]): { info: Map<string, SlideInfo>; positions: Map<string, number> } {
  const info = new Map<string, SlideInfo>()
  const positions = new Map<string, number>()
  let number = 0
  let position = 0
  for (const group of groups) {
    if (group.section) positions.set(group.id, ++position)
    const chapter = group.section ? { title: group.section.title, colour: chapterColour(position) } : null
    for (const node of group.nodes) if (node.type === "slide") info.set(node.id, { number: ++number, sectionId: group.id, chapter })
  }
  return { info, positions }
}

export interface OutlinePanelProps {
  /** What check_specs found; null or left out where the outer part has no check (the Web UI). */
  check?: SpecCheck | null
  /** To tell the chat the outline can be used as it is ("Outline looks good"). */
  tellChat?: DeckPorts["tellChat"]
}

export function OutlinePanel({ check = null, tellChat }: OutlinePanelProps = {}) {
  const t = useTranslations("deckSurface.outline")
  const outline = useOutline()
  const checkGroups = useMemo(() => (check ? groupFindings(check) : []), [check])
  const bySlug = useMemo(() => findingsBySlug(checkGroups), [checkGroups])
  // The list is open while there are errors (they hold up "Outline looks good"); a new check decides again.
  const checkKey = check ? JSON.stringify(check) : ""
  const [checkOpen, setCheckOpen] = useState({ key: checkKey, open: !!check && check.errors.length > 0 })
  if (checkOpen.key !== checkKey) setCheckOpen({ key: checkKey, open: !!check && check.errors.length > 0 })
  const rootRef = useRef<HTMLDivElement | null>(null)
  const listRef = useRef<HTMLDivElement | null>(null)
  const markdownButton = useRef<HTMLButtonElement | null>(null)
  const [drawerOpen, setDrawerOpen] = useState(false)
  const [editingId, setEditingId] = useState<string | null>(null)
  const [newSectionId, setNewSectionId] = useState<string | null>(null)
  const [preambleOpen, setPreambleOpen] = useState(false)
  const [dragView, setDragView] = useState<{ id: string; drop: Drop | null } | null>(null)
  const dragRef = useRef<DragState | null>(null)
  const pending = useRef<Pending | null>(null)
  const pendingFlip = useRef<FlipSnapshot | null>(null)

  const groups = outline?.groups
  const base = outline?.base ?? ""
  const { info, positions } = useMemo(() => slideInfo(groups ?? []), [groups])
  // Each slide of the last saved text, by slug, as its lines: a slide whose lines differ (or a new one) is marked changed.
  const saved = useMemo(() => {
    const doc = parseOutlineDocument(base)
    const lines = new Map<string, string>()
    for (const node of doc.nodes) if (node.type === "slide") lines.set(node.slug, serializeSlide(node, doc.eol).join("\n"))
    return { lines, eol: doc.eol }
  }, [base])

  /* ── Focus and movement after a render ── */
  useLayoutEffect(() => {
    const flip = pendingFlip.current
    if (flip && listRef.current) play(listRef.current, flip)
    pendingFlip.current = null
    const want = pending.current
    if (!want) return
    const root = rootRef.current
    const target = want.kind === "chapter"
      ? elementFor(root, "sectionId", want.id, "")
      : elementFor(root, "slideId", want.id, want.kind === "row" ? "[data-row-button]" : "")
    if (!target) return
    pending.current = null
    if (want.kind !== "reveal") target.focus({ preventScroll: true })
    target.scrollIntoView?.({ block: "nearest" })
  })

  const focusRow = useCallback((id: string) => { pending.current = { kind: "row", id } }, [])

  const closeDrawer = useCallback(() => {
    setDrawerOpen(false)
    markdownButton.current?.focus({ preventScroll: true })
  }, [])

  /** Run an edit that moves rows, and let them glide into their new places. */
  const withFlip = useCallback((edit: () => boolean) => {
    if (listRef.current) pendingFlip.current = measure(listRef.current)
    if (!edit()) pendingFlip.current = null
  }, [])

  const deleteRow = useCallback((store: OutlineContextValue, id: string) => {
    const index = store.slides.findIndex((slide) => slide.id === id)
    const next = store.slides[index + 1] ?? store.slides[index - 1]
    if (next) focusRow(next.id)
    store.deleteSlide(id, (restored) => focusRow(restored))
  }, [focusRow])

  /* ── Keys (design §6.4) ── */
  // The store as of the last render, for the drag's callbacks.
  const keys = useRef({ outline })
  useEffect(() => { keys.current = { outline } })
  useSurfaceKeys(({ event, active }) => {
    const store = outline
    const root = rootRef.current
    if (!store || !root) return
    const onBody = active === null
    if (!onBody && !root.contains(active)) return
    const inField = !onBody && !!active?.closest(FIELD)
    const mod = event.metaKey || event.ctrlKey
    const key = event.key

    if (mod && !event.altKey && key.toLowerCase() === "s") {
      if (!store.canEdit) return
      event.preventDefault()
      if (inField) active?.blur()
      void store.send()
      return
    }
    if (inField) return
    if (key === "Escape") {
      if (!drawerOpen) return
      event.preventDefault()
      closeDrawer()
      return
    }
    if (drawerOpen) return
    if (mod && !event.altKey && key.toLowerCase() === "z") {
      if (!store.canEdit) return
      event.preventDefault()
      if (event.shiftKey) store.redo()
      else store.undo()
      return
    }
    if (mod) return

    // The row keys act on the row that has focus (a row's own buttons included), else on the selected one.
    const row = active?.closest("[data-surface='outline-detail']") ? null : active?.closest<HTMLElement>("[data-surface='outline-row']")
    const id = row?.dataset.slideId ?? store.selectedId
    const index = store.slides.findIndex((slide) => slide.id === store.selectedId)
    if ((key === "ArrowUp" || key === "ArrowDown") && !event.shiftKey) {
      const direction = key === "ArrowUp" ? -1 : 1
      if (event.altKey) {
        if (!store.canEdit || !id) return
        event.preventDefault()
        focusRow(id)
        withFlip(() => store.nudgeSlide(id, direction))
        return
      }
      const next = store.slides[index + direction]
      if (!next) return
      event.preventDefault()
      store.select(next.id)
      focusRow(next.id)
      return
    }
    if (key === "Enter" && !event.altKey && !event.shiftKey) {
      if (!store.canEdit || !id || !(onBody || active?.hasAttribute("data-row-button"))) return
      event.preventDefault()
      setEditingId(id)
      return
    }
    // ⌫ deletes the row the focus is on (the row or one of its buttons), never from the body.
    if ((key === "Backspace" || key === "Delete") && !event.altKey) {
      if (!store.canEdit || !row?.dataset.slideId) return
      event.preventDefault()
      deleteRow(store, row.dataset.slideId)
    }
  }, { scope: rootRef })

  /* ── Drag from a row's grip ── */
  const stopDrag = useCallback(() => {
    const state = dragRef.current
    if (state?.frame && typeof cancelAnimationFrame === "function") cancelAnimationFrame(state.frame)
    dragRef.current = null
    setDragView(null)
    keys.current.outline?.setDragging(false)
  }, [])
  useEffect(() => stopDrag, [stopDrag])

  const placeDrop = useCallback(() => {
    const state = dragRef.current
    const list = listRef.current
    if (!state || !list) return
    const box = list.getBoundingClientRect()
    const drop = dropTarget(state.boxes, state.clientY - box.top + list.scrollTop)
    if (sameDrop(drop, state.drop)) return
    state.drop = drop
    setDragView({ id: state.id, drop })
  }, [])

  const dragHandlers = useMemo<RowDragHandlers>(() => {
    const scrollStep = () => {
      const state = dragRef.current
      const list = listRef.current
      if (!state || !list) return
      const box = list.getBoundingClientRect()
      const by = edgeScroll(state.clientY, box.top, box.bottom)
      if (by === 0) { state.frame = 0; return }
      list.scrollTop += by
      placeDrop()
      state.frame = requestAnimationFrame(scrollStep)
    }
    return {
      onStart: (id) => {
        const list = listRef.current
        if (!list) return
        const box = list.getBoundingClientRect()
        const boxes: RowBox[] = [...list.querySelectorAll<HTMLElement>("[data-drop]")].map((element) => {
          const rect = element.getBoundingClientRect()
          const top = rect.top - box.top + list.scrollTop
          const bottom = rect.bottom - box.top + list.scrollTop
          const sectionId = element.dataset.sectionId ?? "root"
          return element.dataset.drop === "slide"
            ? { kind: "slide", id: element.dataset.slideId ?? "", sectionId, top, bottom }
            : { kind: "chapter-end", sectionId, top, bottom }
        })
        dragRef.current = { id, boxes, drop: null, clientY: 0, frame: 0 }
        setDragView({ id, drop: null })
        keys.current.outline?.setDragging(true)
      },
      onMove: (point: DragPoint) => {
        const state = dragRef.current
        if (!state) return
        state.clientY = point.y
        placeDrop()
        if (!state.frame && typeof requestAnimationFrame === "function") state.frame = requestAnimationFrame(scrollStep)
      },
      onEnd: () => {
        const state = dragRef.current
        stopDrag()
        const store = keys.current.outline
        if (!state?.drop || !store) return
        const { target } = state.drop
        focusRow(state.id)
        withFlip(() => store.moveSlide(state.id, target))
      },
      onCancel: stopDrag,
    }
  }, [placeDrop, stopDrag, focusRow, withFlip])

  if (!outline) return null

  const { canEdit, slides, selectedId, dirty, stats, sendBlock } = outline
  const chapterCount = positions.size
  const selected = slides.find((slide) => slide.id === selectedId) ?? null
  const selectedInfo = selected ? info.get(selected.id) : undefined
  const line = dragView?.drop?.line ?? null
  const changedCount = stats.added + stats.deleted
  const reason = sendBlock === "busy" ? t("busyRefused") : sendBlock === "empty" ? t("emptyRefused") : null
  const preambleRows = outline.preamble === "" ? 0 : outline.preamble.split("\n").length
  const folded = preambleRows > PREAMBLE_ROWS && !preambleOpen

  const isChanged = (slide: SlideNode) => dirty && saved.lines.get(slide.slug) !== serializeSlide(slide, saved.eol).join("\n")
  const step = (direction: -1 | 1) => {
    const index = slides.findIndex((slide) => slide.id === selectedId)
    const next = slides[index + direction]
    if (!next) return
    outline.select(next.id)
    pending.current = { kind: "reveal", id: next.id }
  }
  const detail = (place: "side" | "inline") => (
    <OutlineDetail
      place={place}
      slide={selected}
      number={selectedInfo?.number ?? 0}
      total={slides.length}
      chapter={selectedInfo?.chapter ?? null}
      onPrevious={() => step(-1)}
      onNext={() => step(1)}
      onDuplicate={() => {
        if (!selected) return
        const id = outline.duplicateSlide(selected.id)
        if (id) pending.current = { kind: "reveal", id }
      }}
      findings={selected ? bySlug.get(selected.slug) : undefined}
    />
  )
  const pickSlug = (slug: string) => {
    const slide = slides.find((one) => one.slug === slug)
    if (!slide) return
    outline.select(slide.id)
    pending.current = { kind: "reveal", id: slide.id }
  }
  const onEditDone = (id: string) => (how: FieldDone) => {
    setEditingId((current) => (current === id ? null : current))
    if (how !== "blur") focusRow(id)
  }
  const addSlide = (sectionId: string) => {
    const id = outline.addSlide(sectionId)
    if (id) setEditingId(id)
  }
  const addChapter = () => {
    const id = outline.addSection()
    if (id) setNewSectionId(id)
  }

  const toolButton = "inline-flex h-7 min-w-7 items-center justify-center gap-1.5 rounded-md px-1.5 text-xs text-foreground-muted transition-colors hover:bg-background-hover hover:text-foreground disabled:pointer-events-none disabled:opacity-35 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"

  return (
    <div
      ref={rootRef}
      data-outline-panel=""
      className="@container/outline relative flex min-h-0 flex-1 flex-col overflow-hidden"
    >
      {/* Toolbar */}
      <div className="flex min-h-12 flex-none flex-wrap items-center gap-x-2 gap-y-1 px-6 py-2 text-xs text-foreground-muted @max-[480px]/outline:px-3">
        <span data-surface="outline-counts" className="whitespace-nowrap">
          {t("slideCount", { count: slides.length })}
          <span aria-hidden className="px-1">·</span>
          {t("chapterCount", { count: chapterCount })}
        </span>
        {check && <CheckBadge check={check} open={checkOpen.open} onToggle={() => setCheckOpen((c) => ({ ...c, open: !c.open }))} />}
        <span className="flex-1" />
        {canEdit && (
          <>
            <button type="button" className={toolButton} onClick={() => outline.undo()} disabled={!outline.canUndo} aria-label={t("undo")} title={t("undoShortcut")}>
              <Undo2 className="h-3.5 w-3.5" aria-hidden />
            </button>
            <button type="button" className={toolButton} onClick={() => outline.redo()} disabled={!outline.canRedo} aria-label={t("redo")} title={t("redoShortcut")}>
              <Redo2 className="h-3.5 w-3.5" aria-hidden />
            </button>
          </>
        )}
        <button
          ref={markdownButton}
          type="button"
          className={`${toolButton} border border-border px-2.5 font-mono`}
          onClick={() => setDrawerOpen(true)}
          aria-expanded={drawerOpen}
        >
          <Code2 className="h-3.5 w-3.5" aria-hidden />
          {t("markdown")}
        </button>
        {canEdit && (
          <button
            type="button"
            role="switch"
            aria-checked={outline.polish}
            onClick={() => outline.setPolish(!outline.polish)}
            className={`${toolButton} text-foreground-secondary`}
          >
            <span aria-hidden className={`relative inline-block h-4 w-7 flex-none rounded-full transition-colors ${outline.polish ? "bg-here" : "bg-border-hover"}`}>
              <span className={`absolute left-0 top-0.5 h-3 w-3 rounded-full bg-background transition-transform ${outline.polish ? "translate-x-3.5" : "translate-x-0.5"}`} />
            </span>
            {t("polish")}
          </button>
        )}
        {canEdit && dirty && (
          <div role="group" aria-label={t("unsentChanges", { count: changedCount })} className="flex min-w-0 flex-wrap items-center gap-x-2 gap-y-1">
            <span data-surface="outline-unsent" className="flex items-center gap-1.5 whitespace-nowrap text-foreground-secondary">
              <span aria-hidden className="h-1.5 w-1.5 rounded-full bg-human" />
              {t("unsentChanges", { count: changedCount })}
            </span>
            {reason && <span id="outline-send-reason" className="text-foreground-secondary">{reason}</span>}
            <button type="button" className={`${toolButton} px-2.5`} onClick={() => outline.discard()}>
              {t("discard")}
            </button>
            <button
              type="button"
              onClick={() => void outline.send()}
              disabled={sendBlock !== null}
              aria-describedby={reason ? "outline-send-reason" : undefined}
              title={reason ?? undefined}
              className="inline-flex h-7 items-center gap-1.5 rounded-md bg-primary px-2.5 text-xs font-medium text-primary-foreground transition-opacity hover:opacity-90 disabled:opacity-40 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
            >
              <Send className="h-3.5 w-3.5" aria-hidden />
              {outline.sending ? t("sending") : t("sendChanges")}
              <kbd className="rounded border @max-[480px]/outline:hidden border-primary-foreground/30 px-1 font-mono text-[11px] leading-none opacity-70">{t("sendShortcut")}</kbd>
            </button>
          </div>
        )}
        {check && tellChat && <ProceedButton check={check} tellChat={tellChat} dirty={dirty} busy={outline.busy} />}
      </div>
      {check && checkOpen.open && <CheckList check={check} groups={checkGroups} onPick={pickSlug} />}

      <div className="grid min-h-0 flex-1 grid-cols-1 grid-rows-[minmax(0,1fr)] @min-[800px]/outline:grid-cols-[minmax(0,1fr)_clamp(240px,calc(100%_-_640px),440px)] @min-[800px]/outline:gap-8">
        {/* The list: the deck's title, the preamble, the chapters and their slides */}
        <div ref={listRef} data-surface="outline-list" className="min-h-0 overflow-y-auto px-6 pb-12">
          <div className="max-w-[760px]">
            <div className="px-2 pb-2 pt-1">
              {canEdit ? (
                <EditableField
                  value={outline.deckName}
                  onChange={(value) => outline.setDeckName(value)}
                  label={t("deckTitleField")}
                  name="outline-deck-title"
                  placeholder={t("deckTitlePlaceholder")}
                  className="outline-document-title text-xl font-semibold text-foreground"
                />
              ) : outline.deckName ? (
                <h1 className="outline-document-title text-xl font-semibold text-foreground">{outline.deckName}</h1>
              ) : null}
              {(canEdit || outline.preamble) && (
                <div className="mt-2 text-sm leading-relaxed text-foreground-secondary">
                  {canEdit ? (
                    <EditableField
                      value={outline.preamble}
                      onChange={(value) => outline.setPreamble(value)}
                      label={t("preambleField")}
                      name="outline-preamble"
                      placeholder={t("preamblePlaceholder")}
                      multiline
                      maxRows={folded ? PREAMBLE_ROWS : undefined}
                    />
                  ) : (
                    <p className={`whitespace-pre-wrap ${folded ? "line-clamp-3" : ""}`}>{outline.preamble}</p>
                  )}
                  {canEdit && <ProblemNote problems={outline.problems.get(PREAMBLE)} surface="outline-preamble-problems" />}
                  {preambleRows > PREAMBLE_ROWS && (
                    <button
                      type="button"
                      onClick={() => setPreambleOpen((open) => !open)}
                      aria-expanded={!folded}
                      className="mt-1 rounded-md text-xs text-foreground-muted transition-colors hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                    >
                      {folded ? t("showAll") : t("showLess")}
                    </button>
                  )}
                </div>
              )}
            </div>

            {groups && groups.length === 0 ? (
              <div data-surface="outline-empty" className="px-2 py-10">
                <h2 className="text-base font-semibold text-foreground">{t("emptyTitle")}</h2>
                <p className="mt-1 text-sm text-foreground-secondary">{t("emptyDescription")}</p>
                {canEdit && (
                  <button
                    type="button"
                    onClick={addChapter}
                    className="mt-4 inline-flex h-8 items-center gap-1.5 rounded-md bg-primary px-3 text-sm font-medium text-primary-foreground transition-opacity hover:opacity-90 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                  >
                    <Plus className="h-3.5 w-3.5" aria-hidden />
                    {t("createFirstChapter")}
                  </button>
                )}
              </div>
            ) : (
              groups?.map((group) => {
                const position = positions.get(group.id)
                const colour = position ? chapterColour(position) : null
                const groupSlides = group.nodes.filter((node): node is SlideNode => node.type === "slide")
                return (
                  <section
                    key={group.id}
                    data-surface="outline-chapter"
                    data-chapter={position}
                    className={`relative pb-3 pl-4 ${group.section ? "border-t border-border pt-6 first:border-t-0" : "pt-2"}`}
                  >
                    {colour && <span aria-hidden data-chapter-band className={`absolute bottom-3 left-0 top-6 w-[3px] rounded-sm ${CHAPTER_CLASSES[colour].band}`} />}
                    {group.section && position && colour && (
                      <ChapterHeader
                        section={group.section}
                        position={position}
                        colour={colour}
                        slideCount={groupSlides.length}
                        editTitle={newSectionId === group.id}
                        onTitleDone={() => setNewSectionId(null)}
                        onDelete={() => outline.deleteSection(group.id, (restored) => { pending.current = { kind: "chapter", id: restored } })}
                      />
                    )}
                    <ol
                      role="list"
                      aria-label={group.section ? (group.section.title || t("chapterNumber", { number: position ?? 0 })) : t("listLabel")}
                      className="relative"
                    >
                      {group.nodes.map((node) => {
                        if (node.type === "prose") {
                          if (node.text.trim() === "") return null
                          return <li key={node.id} className="whitespace-pre-wrap py-1 pl-10 pr-2 text-sm text-foreground-muted">{node.text}</li>
                        }
                        if (node.type !== "slide") return null
                        const where = info.get(node.id)
                        const dropLine = line && "before" in line && line.before === node.id ? "before"
                          : line && "after" in line && line.after === node.id ? "after" : null
                        return (
                          <OutlineRow
                            key={node.id}
                            slide={node}
                            sectionId={group.id}
                            number={where?.number ?? 0}
                            selected={node.id === selectedId}
                            changed={isChanged(node)}
                            hasProblems={canEdit && outline.problems.has(node.id)}
                            findings={bySlug.get(node.slug)?.length ?? 0}
                            findingLevel={bySlug.get(node.slug)?.[0]?.level}
                            editing={editingId === node.id}
                            dragged={dragView?.id === node.id}
                            dropLine={dropLine}
                            detail={<div className="@min-[800px]/outline:hidden">{detail("inline")}</div>}
                            drag={dragHandlers}
                            onSelect={() => outline.select(node.id)}
                            onEdit={() => setEditingId(node.id)}
                            onEditDone={onEditDone(node.id)}
                            onDelete={() => deleteRow(outline, node.id)}
                          />
                        )
                      })}
                    </ol>
                    {canEdit && (
                      <button
                        type="button"
                        data-drop="chapter-end"
                        data-section-id={group.id}
                        onClick={() => addSlide(group.id)}
                        className="relative ml-8 mt-0.5 flex h-7 items-center gap-1.5 rounded-md px-2 text-xs text-foreground-muted transition-colors hover:bg-background-hover hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                      >
                        {line && "chapterEnd" in line && line.chapterEnd === group.id && (
                          <span aria-hidden data-drop-line="chapter-end" className="pointer-events-none absolute -left-6 -top-px right-0 h-0.5 rounded-full bg-human" />
                        )}
                        <Plus className="h-3 w-3" aria-hidden />
                        {t("addSlide")}
                      </button>
                    )}
                  </section>
                )
              })
            )}

            {canEdit && groups && groups.length > 0 && (
              <button
                type="button"
                onClick={addChapter}
                className="ml-4 mt-2 flex h-7 items-center gap-1.5 rounded-md border border-dashed border-border-hover px-2 text-xs text-foreground-muted transition-colors hover:bg-background-hover hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
              >
                <Plus className="h-3 w-3" aria-hidden />
                {t("addChapter")}
              </button>
            )}
            {canEdit && slides.length > 0 && <p className="ml-4 mt-5 text-xs text-foreground-muted">{t("keyHint")}</p>}
          </div>
        </div>

        {/* The detail, on the right from 800 px of the panel */}
        <div className="hidden min-h-0 overflow-y-auto pb-12 pr-6 pt-1 @min-[800px]/outline:block">
          {detail("side")}
        </div>
      </div>

      <MarkdownDrawer open={drawerOpen} operations={outline.operations} onClose={closeDrawer} />
      <div className="sr-only" aria-live="polite" aria-atomic="true">{outline.announcement}</div>
    </div>
  )
}
