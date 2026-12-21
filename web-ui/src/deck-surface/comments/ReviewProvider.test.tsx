// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { act, cleanup } from "@testing-library/react"
import { renderWithIntl } from "@/test/renderWithIntl"
import { PORT_SETS, type MemoryPorts } from "@/deck-surface/testing/memoryPorts"
import type { Notify, SurfaceNotice } from "@/deck-surface/ui/Notice"
import { ReviewProvider, UNDO_MS, useReview, type ReviewContextValue, type SubmittedReview } from "./ReviewProvider"
import { loadDrafts } from "./drafts"
import { MAX_COMMENTS } from "./limits"

let api: ReviewContextValue
const setApi = (value: ReviewContextValue | null) => { api = value as ReviewContextValue }
function Capture() {
  setApi(useReview())
  return null
}

const openChat = vi.fn()

/** A notice's place that shows nothing and remembers what it was asked to show. */
const notices: SurfaceNotice[] = []
const notify: Notify = (notice) => {
  notices.push(notice)
  let open = true
  return () => {
    if (!open) return
    open = false
    notice.onClose?.()
  }
}

// The same behaviour whichever set of ports the surface is given: the Web UI's or a view's.
describe.each(PORT_SETS)("ReviewProvider ($name ports)", ({ make }) => {
  let ports: MemoryPorts

  function provider(props: Partial<React.ComponentProps<typeof ReviewProvider>> = {}) {
    return (
      <ReviewProvider
        deckId="d1" slugs={["intro", "sales"]} enabled agentBusy={false} openChat={openChat}
        createRequest={ports.ports.submitComments} storage={ports.ports.storage} notify={notify} {...props}
      >
        <Capture />
      </ReviewProvider>
    )
  }
  const renderProvider = (props: Partial<React.ComponentProps<typeof ReviewProvider>> = {}) => renderWithIntl(provider(props))

  /** Draw a frame and save its text, as the canvas and card do. */
  function addSaved(slide: string, text: string, rect: [number, number, number, number] = [10.4, 20.6, 300.2, 200.7]) {
    let name: string | null = ""
    act(() => { name = api.addFrame(slide, rect) })
    act(() => { api.setEditorText(text) })
    act(() => { api.closeEditor(true) })
    return name
  }

  beforeEach(() => {
    ports = make()
    notices.length = 0
    vi.clearAllMocks()
  })
  afterEach(() => { vi.useRealTimers() })

  it("useReview is null without a provider", () => {
    renderWithIntl(<Capture />)
    expect(api).toBeNull()
  })

  it("names frames in sequence, opens the editor, and opens the chat on the first frame", () => {
    renderProvider()
    let a: string | null = ""
    act(() => { a = api.addFrame("intro", [0, 0, 100, 100]) })
    expect(a).toBe("A")
    expect(api.editor).toEqual({ key: "A", isNew: true })
    expect(api.selected).toBe("A")
    expect(api.hintSeen).toBe(true)
    expect(openChat).toHaveBeenCalledTimes(1)
    act(() => { api.setEditorText("x"); api.closeEditor(true) })
    expect(addSaved("sales", "y")).toBe("B")
    expect(openChat).toHaveBeenCalledTimes(1)
  })

  it("keeps drafts across a remount where there is a storage port, per deck; without one they live with the provider", () => {
    const { unmount } = renderProvider()
    addSaved("intro", "make the logo smaller")
    unmount()
    renderProvider()
    if (ports.storage) {
      expect(api.drafts.map(d => [d.name, d.text])).toEqual([["A", "make the logo smaller"]])
      expect(addSaved("intro", "next")).toBe("B")
      expect(JSON.parse(ports.storage.get("sdpm-review-drafts:d1")!).frames).toHaveLength(2)
    } else {
      expect(api.drafts).toEqual([])
    }
    cleanup()
    renderProvider({ deckId: "d2" })
    expect(api.drafts).toEqual([])
  })

  it("without a port to send through, the tool is off", () => {
    renderProvider({ createRequest: undefined })
    expect(api.enabled).toBe(false)
    cleanup()
    renderProvider()
    expect(api.enabled).toBe(true)
  })

  it("a frame stays without a comment; only Esc on a frame just drawn cancels it", () => {
    renderProvider()
    act(() => { api.addFrame("intro", [0, 0, 100, 100]) })
    act(() => { api.closeEditor(true) })
    expect(api.drafts.map(d => [d.name, d.text])).toEqual([["A", ""]])
    expect(api.readyDrafts).toHaveLength(1)

    // Esc (cancel) on a new frame removes it without undo, even with typed text.
    act(() => { api.addFrame("intro", [0, 0, 100, 100]) })
    act(() => { api.setEditorText("typed") })
    act(() => { api.closeEditor(false) })
    expect(api.drafts.map(d => d.name)).toEqual(["A"])
    expect(api.canUndo).toBe(false)

    // Emptying a saved comment keeps the frame; cancelling an existing frame keeps it.
    addSaved("intro", "keep")
    act(() => { api.openEditor("C") })
    act(() => { api.setEditorText("   ") })
    act(() => { api.closeEditor(true) })
    act(() => { api.openEditor("A") })
    act(() => { api.closeEditor(false) })
    expect(api.drafts.map(d => [d.name, d.text])).toEqual([["A", ""], ["C", ""]])
    expect(notices).toEqual([])
  })

  it("strips the whitespace the servers strip (U+001C, U+0085) from a comment", () => {
    renderProvider()
    addSaved("intro", "\u001c\u0085 ")
    expect(api.drafts.map(d => d.text)).toEqual([""])
  })

  it("can submit with a comment or a note, not with frames alone", async () => {
    renderProvider()
    expect(api.canSubmit("note")).toBe(false)
    addSaved("intro", "")
    expect(api.canSubmit("")).toBe(false)
    expect(api.canSubmit(" \u0085")).toBe(false)
    expect(api.canSubmit("overall")).toBe(true)
    await act(async () => { await expect(api.submit("")).rejects.toThrow() })
    expect(ports.calls).toEqual([])
    expect(api.drafts).toHaveLength(1)
    addSaved("sales", "bigger")
    expect(api.canSubmit("")).toBe(true)
  })

  it("cancel keeps the saved text", () => {
    renderProvider()
    addSaved("intro", "original")
    act(() => { api.openEditor("A") })
    act(() => { api.setEditorText("changed") })
    act(() => { api.closeEditor(false) })
    expect(api.drafts[0].text).toBe("original")
  })

  it("delete names the drafts that reference it, and undo restores the frame in place (R2.7)", () => {
    renderProvider()
    addSaved("intro", "first")
    addSaved("intro", "same colour as @A")
    addSaved("sales", "third")
    act(() => { api.deleteFrame("A") })
    expect(api.drafts.map(d => d.name)).toEqual(["B", "C"])
    expect(notices).toHaveLength(1)
    expect(notices[0]).toMatchObject({ kind: "info", text: "Deleted comment A (referenced by B)", duration: 6000 })
    expect(notices[0].action?.label).toBe("Undo")
    act(() => { notices[0].action!.run() })
    expect(api.drafts.map(d => d.name)).toEqual(["A", "B", "C"])
    expect(api.selected).toBe("A")
    expect(api.canUndo).toBe(false)
  })

  it("a delete can be undone for as long as its notice is there", () => {
    const closers: (() => void)[] = []
    const shown: Notify = (notice) => {
      const close = () => notice.onClose?.()
      closers.push(close)
      return close
    }
    renderProvider({ notify: shown })
    addSaved("intro", "first")
    act(() => { api.deleteFrame("A") })
    expect(api.canUndo).toBe(true)
    // The notice goes (its time was up, or it was pushed out): so does the undo.
    act(() => { closers[0]() })
    expect(api.canUndo).toBe(false)
    act(() => { api.undoDelete() })
    expect(api.drafts).toEqual([])
  })

  it("a second delete takes the first one's notice away and keeps its own undo", () => {
    const open = new Set<SurfaceNotice>()
    const shown: Notify = (notice) => {
      open.add(notice)
      return () => { if (open.delete(notice)) notice.onClose?.() }
    }
    renderProvider({ notify: shown })
    addSaved("intro", "first")
    addSaved("intro", "second")
    act(() => { api.deleteFrame("A") })
    act(() => { api.deleteFrame("B") })
    expect([...open].map(n => n.text)).toEqual(["Deleted comment B"])
    expect(api.canUndo).toBe(true)
    act(() => { api.undoDelete() })
    expect(api.drafts.map(d => d.name)).toEqual(["B"])
    expect(open.size).toBe(0)
  })

  it("where no notice can be shown, the delete is silent and can be undone for the time a notice would stay", () => {
    vi.useFakeTimers()
    renderProvider({ notify: undefined })
    addSaved("intro", "first")
    act(() => { api.deleteFrame("A") })
    act(() => { vi.advanceTimersByTime(UNDO_MS - 1) })
    expect(api.canUndo).toBe(true)
    act(() => { vi.advanceTimersByTime(1) })
    expect(api.canUndo).toBe(false)
  })

  it("submit sends integer rects, clears the drafts, keeps the sequence and turns the tool off", async () => {
    renderProvider()
    act(() => { api.setToolOn(true) })
    addSaved("intro", "\u0085 bigger \u001c")
    addSaved("sales", "@A colour")
    addSaved("gone", "slide was deleted")
    addSaved("sales", "")
    let created: SubmittedReview | null = null
    await act(async () => { created = await api.submit("\u001f overall note \u0085") })
    expect(created).toMatchObject({ id: "20260101-000000-0001", message: "[review:20260101-000000-0001]" })
    expect(ports.submissions).toEqual([{
      note: "overall note",
      comments: [
        { name: "A", slide: "intro", rect: [10, 21, 300, 201], text: "bigger" },
        { name: "B", slide: "sales", rect: [10, 21, 300, 201], text: "@A colour" },
        { name: "D", slide: "sales", rect: [10, 21, 300, 201], text: "" },
      ],
    }])
    // The sent frames leave the canvas at once.
    expect(api.drafts).toEqual([])
    expect(api.toolOn).toBe(false)
    expect(addSaved("intro", "after")).toBe("E")
  })

  it("restore puts the sent frames back in front of frames drawn since, once", async () => {
    renderProvider()
    addSaved("intro", "first")
    addSaved("sales", "second")
    let created: SubmittedReview | null = null
    await act(async () => { created = await api.submit("") })
    addSaved("intro", "drawn while sending")
    act(() => { created!.restore() })
    expect(api.drafts.map(d => [d.name, d.text])).toEqual([["A", "first"], ["B", "second"], ["C", "drawn while sending"]])
    expect(api.drafts[0].rect).toEqual([10.4, 20.6, 300.2, 200.7])
    act(() => { created!.restore() })
    expect(api.drafts).toHaveLength(3)
    expect(api.readyDrafts).toHaveLength(3)
  })

  it("restore writes the frames back to their deck's drafts when another deck is open", async () => {
    const { rerender } = renderProvider()
    addSaved("intro", "first")
    let created: SubmittedReview | null = null
    await act(async () => { created = await api.submit("") })
    rerender(provider({ deckId: "d2" }))
    act(() => { created!.restore() })
    expect(api.drafts).toEqual([])
    rerender(provider({ deckId: "d1" }))
    expect(api.drafts.map(d => d.text)).toEqual(["first"])
  })

  it("restore after the provider is gone writes the frames to their deck's stored drafts", async () => {
    const { unmount } = renderProvider()
    addSaved("intro", "first")
    let created: SubmittedReview | null = null
    await act(async () => { created = await api.submit("") })
    unmount()
    expect(() => created!.restore()).not.toThrow()
    // Only a surface with a storage port keeps drafts past the provider.
    if (ports.storage) expect(loadDrafts(ports.storage, "d1").frames.map(d => d.text)).toEqual(["first"])
  })

  it("draws no frame past MAX_COMMENTS", () => {
    renderProvider()
    act(() => { for (let i = 0; i < MAX_COMMENTS; i++) api.addFrame("intro", [i, 0, 10, 10]) })
    expect(api.drafts).toHaveLength(MAX_COMMENTS)
    expect(api.full).toBe(true)
    let refused: string | null = ""
    act(() => { refused = api.addFrame("sales", [0, 0, 10, 10]) })
    expect(refused).toBeNull()
    expect(api.drafts).toHaveLength(MAX_COMMENTS)
    act(() => { api.deleteFrame(api.drafts[0].name) })
    expect(api.full).toBe(false)
  })

  it("a comment chosen from a list brings its slide on screen (onReveal)", () => {
    const onReveal = vi.fn()
    renderProvider({ onReveal })
    addSaved("sales", "here")
    act(() => { api.focusFrame("A") })
    expect(onReveal).toHaveBeenCalledWith("sales")
    expect(api.selected).toBe("A")
  })

  it("submit builds the request with the createRequest it is given (a style's slides, built in the browser)", async () => {
    const createRequest = vi.fn().mockResolvedValue({ id: "20261112-213600-c0de", message: "[review:20261112-213600-c0de] style" })
    renderProvider({ deckId: "style:brand-blue", slugs: ["1", "2"], createRequest })
    addSaved("2", "bigger")
    let created: SubmittedReview | null = null
    await act(async () => { created = await api.submit("note") })
    expect(createRequest).toHaveBeenCalledWith({
      note: "note",
      comments: [{ name: "A", slide: "2", rect: [10, 21, 300, 201], text: "bigger" }],
    })
    expect(ports.submissions).toEqual([])
    expect(created).toMatchObject({ id: "20261112-213600-c0de", message: "[review:20261112-213600-c0de] style" })
    expect(api.drafts).toEqual([])
  })

  it("submit failure keeps the drafts", async () => {
    ports.refuseSubmit("boom")
    renderProvider()
    addSaved("intro", "keep me")
    await act(async () => { await expect(api.submit("")).rejects.toThrow("boom") })
    expect(api.drafts.map(d => d.text)).toEqual(["keep me"])
  })

  it("changing deck resets the tool and selection", () => {
    const { rerender } = renderProvider()
    act(() => { api.setToolOn(true) })
    addSaved("intro", "x")
    act(() => { api.select("A") })
    rerender(provider({ deckId: "d2", slugs: ["intro"] }))
    expect(api.toolOn).toBe(false)
    expect(api.selected).toBeNull()
    expect(api.drafts).toEqual([])
  })

  it("a storage port that throws does not stop drawing", () => {
    const reported = vi.spyOn(console, "error").mockImplementation(() => {})
    const broken = { get: () => { throw new Error("denied") }, set: () => { throw new Error("full") } }
    renderProvider({ storage: broken })
    expect(addSaved("intro", "still here")).toBe("A")
    expect(api.drafts.map(d => d.text)).toEqual(["still here"])
    expect(reported).toHaveBeenCalledTimes(1)
    reported.mockRestore()
  })
})
