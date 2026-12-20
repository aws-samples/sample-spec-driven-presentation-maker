// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { act, fireEvent, screen, waitFor } from "@testing-library/react"
import type { ReactNode } from "react"
import { renderWithIntl } from "@/test/renderWithIntl"
import { PORT_SETS, type MemoryPorts } from "@/deck-surface/testing/memoryPorts"
import { NoticeProvider } from "@/deck-surface/ui/Notice"
import { HANDED_NOTICE_MS, OutlineProvider, POLISH_KEY, useOutline, type OutlineContextValue, type OutlinePorts } from "./store"

const OUTLINE = [
  "# Deck",
  "",
  "## Opening",
  "",
  "- [one] First claim",
  "  - body: First body",
  "",
  "- [two] Second claim",
  "",
].join("\n")
const EDITED = OUTLINE.replace("First claim", "Edited claim")

let api: OutlineContextValue
const setApi = (value: OutlineContextValue | null) => { api = value as OutlineContextValue }
function Capture() {
  setApi(useOutline())
  return null
}

const notices = () => [...document.querySelectorAll<HTMLElement>("[data-surface-notice]")]
  .map((el) => ({ kind: el.dataset.surfaceNotice, text: el.querySelector("span")?.textContent, action: el.querySelector("button:not([aria-label])")?.textContent ?? null }))
const noticeButton = (name: string) => screen.getByRole("button", { name })
/** Let a call that is not awaited (a notice's button) finish. */
const flush = () => act(async () => { for (let i = 0; i < 10; i++) await Promise.resolve() })

describe.each(PORT_SETS)("the outline's store ($name ports)", ({ name, make }) => {
  let ports: MemoryPorts
  const onDirtyChange = vi.fn()

  function tree(props: { deckId?: string; outline?: string | null; ports?: OutlinePorts; agentBusy?: boolean; children?: ReactNode } = {}) {
    return (
      <NoticeProvider>
        <OutlineProvider
          deckId={props.deckId ?? "d1"} outline={props.outline === undefined ? OUTLINE : props.outline}
          ports={props.ports ?? ports.ports} agentBusy={props.agentBusy ?? false} onDirtyChange={onDirtyChange}
        >
          {props.children ?? <Capture />}
        </OutlineProvider>
      </NoticeProvider>
    )
  }
  const renderStore = (props: Parameters<typeof tree>[0] = {}) => {
    const view = renderWithIntl(tree(props))
    return { ...view, rerender: (next: Parameters<typeof tree>[0] = {}) => view.rerender(tree(next)) }
  }
  const editFirstClaim = (text = "Edited claim") => {
    const before = api.snapshot()
    act(() => { api.setSlideMessage(api.slides[0].id, text) })
    act(() => { api.commit(before) })
  }
  const portCalls = () => ports.calls.filter((call) => call.port === "saveOutline" || call.port === "tellChat")

  beforeEach(() => {
    ports = make()
    onDirtyChange.mockClear()
  })
  afterEach(() => { vi.useRealTimers() })

  it("saves, then tells the chat the message built from the edit", async () => {
    renderStore()
    editFirstClaim()
    expect(api.dirty).toBe(true)
    expect(api.sendBlock).toBeNull()
    await act(async () => { await api.send() })

    expect(portCalls().map((call) => call.port)).toEqual(["saveOutline", "tellChat"])
    expect(portCalls()[0].args).toEqual([EDITED, OUTLINE])
    const [message] = portCalls()[1].args as [{ text: string; display: string }]
    expect(message.text).toContain("I manually edited outline.md.")
    expect(message.text).toContain("-- [one] First claim\n+- [one] Edited claim")
    expect(message.text).toContain("Keep the intent, but polish any rough wording.")
    expect(message.text).not.toContain("overwrote")
    expect(message.display).toBe("📝 Edited and sent outline (+1 lines / −1 lines)")
    expect(ports.told).toEqual([message])
    expect(api.dirty).toBe(false)
    expect(api.base).toBe(EDITED)
    expect(api.canUndo).toBe(false)
  })

  it("says what became of the message: sent, or passed with a way to pass it again for 20 s", async () => {
    vi.useFakeTimers()
    renderStore()
    editFirstClaim()
    await act(async () => { await api.send() })
    if (name === "webui") {
      expect(notices()).toEqual([{ kind: "success", text: "Changes sent", action: null }])
      return
    }
    expect(notices()).toEqual([{ kind: "info", text: "Saved and passed to the chat", action: "Pass again" }])
    act(() => { vi.advanceTimersByTime(HANDED_NOTICE_MS - 1) })
    expect(notices()).toHaveLength(1)
    fireEvent.click(noticeButton("Pass again"))
    await flush()
    expect(ports.told).toHaveLength(2)
    expect(ports.told[1]).toEqual(ports.told[0])
    act(() => { vi.advanceTimersByTime(HANDED_NOTICE_MS) })
    expect(notices()).toEqual([])
  })

  it("a chat that refuses leaves the outline saved, and passing again sends the same message", async () => {
    renderStore()
    editFirstClaim()
    ports.refuseTellChat("The chat is busy.")
    await act(async () => { await api.send() })
    expect(api.dirty).toBe(false)
    expect(api.base).toBe(EDITED)
    expect(notices()).toEqual([{ kind: "error", text: "Saved, but couldn’t pass it to the chat: The chat is busy.", action: "Pass again" }])
    const refused = portCalls()[1].args[0]

    fireEvent.click(noticeButton("Pass again"))
    await flush()
    expect(portCalls().map((call) => call.port)).toEqual(["saveOutline", "tellChat", "tellChat"])
    expect(ports.told).toEqual([refused])
  })

  it("a save that fails keeps the edit and tells nothing", async () => {
    renderStore()
    editFirstClaim()
    ports.refuseSaveOutline("Disk full.")
    await act(async () => { await api.send() })
    expect(notices()).toEqual([{ kind: "error", text: "Couldn’t save the outline: Disk full.", action: null }])
    expect(portCalls().map((call) => call.port)).toEqual(["saveOutline"])
    expect(api.dirty).toBe(true)
    expect(api.currentText).toBe(EDITED)

    // The next save that works takes the error away.
    await act(async () => { await api.send() })
    expect(notices().map((notice) => notice.kind)).not.toContain("error")
  })

  it("refuses while the agent works, without edits, and with an empty outline", async () => {
    const { rerender } = renderStore({ agentBusy: true })
    expect(api.sendBlock).toBe("clean")
    editFirstClaim()
    expect(api.sendBlock).toBe("busy")
    await act(async () => { await api.send() })
    expect(portCalls()).toEqual([])

    rerender({ outline: "- [only] One\n" })
    act(() => { api.discard() })
    act(() => { api.deleteSlide(api.slides[0].id) })
    expect(api.currentText.trim()).toBe("")
    expect(api.sendBlock).toBe("empty")
    await act(async () => { await api.send() })
    expect(portCalls()).toEqual([])
  })

  it("without saveOutline it is read-only", async () => {
    renderStore({ ports: { ...ports.ports, saveOutline: undefined } })
    expect(api.canEdit).toBe(false)
    expect(api.sendBlock).toBe("readOnly")
    act(() => { api.setSlideMessage(api.slides[0].id, "Typed") })
    act(() => { api.deleteSlide(api.slides[0].id) })
    expect(api.addSlide("root")).toBe("")
    expect(api.dirty).toBe(false)
    expect(api.slides.map((slide) => slide.message)).toEqual(["First claim", "Second claim"])
  })

  it("keeps the edits while the panel is not drawn (another tab)", () => {
    const { rerender } = renderStore()
    editFirstClaim()
    const updated = OUTLINE.replace("Second claim", "Agent update")
    rerender({ children: <p>The brief</p> })
    rerender({ children: <p>The brief</p>, outline: updated })
    rerender({ outline: updated })
    expect(api.dirty).toBe(true)
    expect(api.currentText).toBe(EDITED)
    expect(api.latestSeen).toBe(updated)
    expect(onDirtyChange.mock.calls).toEqual([[true]])
  })

  it("a save that ends after another deck opened tells that deck's chat nothing", async () => {
    let finish: (value: { replaced: boolean }) => void = () => {}
    const held: OutlinePorts = { ...ports.ports, saveOutline: () => new Promise((resolve) => { finish = resolve }) }
    const view = renderStore({ ports: held })
    editFirstClaim()
    let sending: Promise<void> = Promise.resolve()
    act(() => { sending = api.send() })
    view.rerender({ ports: held, deckId: "d2", outline: OUTLINE })
    await act(async () => { finish({ replaced: false }); await sending })
    expect(ports.calls.filter((call) => call.port === "tellChat")).toEqual([])
    expect(api.deckId).toBe("d2")
    expect(api.dirty).toBe(false)
    expect(notices()).toEqual([])
  })

  it("says when a row's drag starts and stops, once each", () => {
    const onDraggingChange = vi.fn()
    renderWithIntl(
      <NoticeProvider>
        <OutlineProvider deckId="d1" outline={OUTLINE} ports={ports.ports} agentBusy={false} onDraggingChange={onDraggingChange}>
          <Capture />
        </OutlineProvider>
      </NoticeProvider>,
    )
    act(() => { api.setDragging(true); api.setDragging(true); api.setDragging(false) })
    expect(onDraggingChange.mock.calls).toEqual([[true], [false]])
  })

  it("a save after the file changed says it was overwritten", async () => {
    const { rerender } = renderStore()
    editFirstClaim()
    rerender({ outline: OUTLINE.replace("Second claim", "Agent update") })
    await act(async () => { await api.send() })
    expect((portCalls()[1].args[0] as { text: string }).text).toContain("but I overwrote it with my version")
    expect(onDirtyChange.mock.calls).toEqual([[true], [false]])
  })

  it("follows the deck while there are no edits, and starts again for another deck", () => {
    const { rerender } = renderStore()
    rerender({ outline: OUTLINE.replace("Second claim", "Agent update") })
    expect(api.slides[1].message).toBe("Agent update")
    editFirstClaim()
    act(() => { api.select(api.slides[1].id) })
    rerender({ deckId: "d2", outline: "- [x] Other deck\n" })
    expect(api.deckId).toBe("d2")
    expect(api.slides.map((slide) => slide.slug)).toEqual(["x"])
    expect(api.dirty).toBe(false)
    expect(api.canUndo).toBe(false)
    expect(api.selectedId).toBe(api.slides[0].id)
  })

  it("keeps the choice to polish the wording", async () => {
    ports.storage?.set(POLISH_KEY, "false")
    renderStore()
    expect(api.polish).toBe(name === "view")
    act(() => { api.setPolish(false) })
    editFirstClaim()
    await act(async () => { await api.send() })
    expect((portCalls()[1].args[0] as { text: string }).text).not.toContain("polish")
    act(() => { api.setPolish(true) })
    expect(api.polish).toBe(true)
    if (ports.storage) expect(ports.storage.get(POLISH_KEY)).toBe("true")
  })

  it("deleting a slide selects the next one and offers Undo for 6 s", async () => {
    vi.useFakeTimers()
    renderStore()
    const [first, second] = api.slides
    act(() => { api.select(first.id) })
    const onUndo = vi.fn()
    act(() => { api.deleteSlide(first.id, onUndo) })
    expect(api.slides.map((slide) => slide.slug)).toEqual(["two"])
    expect(api.selectedId).toBe(second.id)
    expect(notices()).toEqual([{ kind: "info", text: "Deleted “First claim”", action: "Undo" }])
    act(() => { vi.advanceTimersByTime(50) })
    expect(api.announcement).toBe("Deleted “First claim”. 1 slide remains. Press Command Z to undo.")

    fireEvent.click(noticeButton("Undo"))
    expect(api.slides.map((slide) => slide.slug)).toEqual(["one", "two"])
    expect(api.selectedId).toBe(first.id)
    expect(onUndo).toHaveBeenCalledWith(first.id)

    act(() => { api.deleteSlide(first.id) })
    act(() => { vi.advanceTimersByTime(5999) })
    expect(notices()).toHaveLength(1)
    act(() => { vi.advanceTimersByTime(1) })
    expect(notices()).toEqual([])
  })

  it("deleting a chapter keeps its slides and offers Undo", () => {
    renderStore()
    const chapter = api.groups.find((group) => group.section)!.section!
    act(() => { api.deleteSection(chapter.id) })
    expect(api.groups.map((group) => group.section?.title ?? null)).toEqual([null])
    expect(api.slides).toHaveLength(2)
    expect(notices()).toEqual([{ kind: "info", text: "Deleted chapter “Opening”; its slides remain in the previous chapter", action: "Undo" }])
    fireEvent.click(noticeButton("Undo"))
    expect(api.groups.map((group) => group.section?.title ?? null)).toEqual(["Opening"])
  })

  it("adds, duplicates and moves slides as one history step each", async () => {
    renderStore()
    const chapter = api.groups[0].id
    let added = ""
    act(() => { added = api.addSlide(chapter) })
    expect(api.selectedId).toBe(added)
    let copy = ""
    act(() => { copy = api.duplicateSlide(api.slides[0].id) })
    expect(api.slides.map((slide) => slide.slug)).toEqual(["one", "one-copy", "two", "slide-3"])
    expect(api.selectedId).toBe(copy)
    act(() => { api.nudgeSlide(copy, 1) })
    expect(api.slides.map((slide) => slide.slug)).toEqual(["one", "two", "one-copy", "slide-3"])
    act(() => { api.moveSlide(copy, { kind: "slide", id: api.slides[0].id }) })
    expect(api.slides.map((slide) => slide.slug)).toEqual(["one-copy", "one", "two", "slide-3"])
    await waitFor(() => expect(api.announcement).toBe("Moved to slide 1."))
    act(() => { api.undo(); api.undo(); api.undo(); api.undo() })
    expect(api.currentText).toBe(OUTLINE)
    expect(api.problems.size).toBe(0)
  })

  it("is in Japanese where the reader reads Japanese", async () => {
    renderWithIntl(tree(), { locale: "ja" })
    editFirstClaim()
    await act(async () => { await api.send() })
    expect(notices()[0].text).toBe(name === "webui" ? "変更を送信しました" : "保存して、チャットに渡しました")
    expect((portCalls()[1].args[0] as { text: string }).text).toContain("outline.md を手動で編集しました。")
  })
})
