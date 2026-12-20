// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * The tray: the comments not sent yet, sent from here alone. Run against the Web UI's ports
 * (`tellChat` resolves `sent`) and a view's (`handed`).
 */

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { act, fireEvent, screen, within } from "@testing-library/react"
import { renderWithIntl } from "@/test/renderWithIntl"
import { PORT_SETS, type MemoryPorts } from "@/deck-surface/testing/memoryPorts"
import { NoticeProvider } from "@/deck-surface/ui/Notice"
import { ReviewProvider, useReview, type ReviewContextValue } from "./ReviewProvider"
import { loadDrafts } from "./drafts"
import { MAX_COMMENTS } from "./limits"
import { HANDED_LINE_MS, SENT_LINE_MS, Tray } from "./Tray"

let api: ReviewContextValue
const setApi = (value: ReviewContextValue | null) => { api = value as ReviewContextValue }
function Capture() {
  setApi(useReview())
  return null
}

const SENT = "Change requested"
const HANDED = "Passed to the chat. If you cleared it there, you can restore the drafts."

describe.each(PORT_SETS)("Tray ($name ports)", ({ name, make }) => {
  let ports: MemoryPorts

  type TrayProps = Partial<React.ComponentProps<typeof Tray>>
  type ProviderProps = Partial<React.ComponentProps<typeof ReviewProvider>>
  function tree(props: TrayProps = {}, provider: ProviderProps = {}) {
    return (
      <NoticeProvider>
        <ReviewProvider
          deckId="d1" slugs={["intro", "sales"]} enabled agentBusy={false}
          createRequest={ports.ports.submitComments} storage={ports.ports.storage} {...provider}
        >
          <Capture />
          <Tray side={false} tellChat={ports.ports.tellChat} {...props} />
        </ReviewProvider>
      </NoticeProvider>
    )
  }
  const renderTray = (props: TrayProps = {}, provider: ProviderProps = {}) => {
    const view = renderWithIntl(tree(props, provider))
    return { ...view, rerender: (next: TrayProps = {}, nextProvider: ProviderProps = {}) => view.rerender(tree({ ...props, ...next }, { ...provider, ...nextProvider })) }
  }

  function addSaved(slide: string, text: string) {
    act(() => { api.addFrame(slide, [10, 20, 300, 200]) })
    act(() => { api.setEditorText(text) })
    act(() => { api.closeEditor(true) })
  }
  const sendButton = () => screen.getByRole("button", { name: "Request changes" }) as HTMLButtonElement
  const noteField = () => screen.getByRole("textbox", { name: "Note for the whole request" }) as HTMLTextAreaElement
  const line = () => document.querySelector("[data-review-tray-line]")?.textContent ?? null
  const notices = () => [...document.querySelectorAll("[data-surface-notice]")].map((n) => n.textContent)
  const send = async () => { await act(async () => { fireEvent.click(sendButton()) }) }

  beforeEach(() => {
    ports = make()
    localStorage.clear()
  })
  afterEach(() => { vi.useRealTimers() })

  it("draws nothing without tellChat or without the comment tool", () => {
    const { rerender } = renderTray({ tellChat: undefined })
    expect(document.querySelector("[data-review-tray]")).toBeNull()
    rerender({ tellChat: ports.ports.tellChat }, { createRequest: undefined })
    expect(document.querySelector("[data-review-tray]")).toBeNull()
  })

  it("under the stage it keeps its row while empty, starts closed, and opens to the list and the note", () => {
    renderTray()
    const tray = document.querySelector<HTMLElement>("[data-review-tray]")!
    expect(tray.dataset.reviewTray).toBe("bottom")
    expect(tray.className).toContain("invisible")
    addSaved("intro", "bigger")
    expect(tray.className).not.toContain("invisible")
    expect(tray.dataset.open).toBe("false")
    expect(screen.getByText("1 comment")).toBeTruthy()
    expect(screen.queryByRole("textbox")).toBeNull()
    fireEvent.click(screen.getByRole("button", { name: "Show frames" }))
    expect(tray.dataset.open).toBe("true")
    expect(screen.getByRole("button", { name: "Comment A" }).textContent).toContain("bigger")
    expect(noteField().maxLength).toBe(4000)
  })

  it("beside the stage it is always open, and says where comments come from while there are none", () => {
    renderTray({ side: true })
    const tray = document.querySelector<HTMLElement>("[data-review-tray]")!
    expect(tray.dataset.reviewTray).toBe("side")
    expect(tray.dataset.open).toBe("true")
    expect(tray.textContent).toContain("No comments yet.")
    expect(sendButton().disabled).toBe(true)
  })

  it("a new openSignal opens it (showComments, the count button)", () => {
    const { rerender } = renderTray()
    addSaved("intro", "bigger")
    rerender({ openSignal: 1 })
    expect(document.querySelector<HTMLElement>("[data-review-tray]")!.dataset.open).toBe("true")
  })

  it("a row brings its slide on screen and selects its comment", () => {
    const onReveal = vi.fn()
    renderTray({ side: true }, { onReveal })
    addSaved("sales", "here")
    fireEvent.click(screen.getByRole("button", { name: "Comment A" }))
    expect(onReveal).toHaveBeenCalledWith("sales")
    expect(api.selected).toBe("A")
  })

  it("says why it cannot send: the agent is busy, or there is nothing to ask", () => {
    const { rerender } = renderTray({ side: true })
    addSaved("intro", "")
    expect(sendButton().disabled).toBe(true)
    expect(screen.getByText("Add a comment or a message to send")).toBeTruthy()
    fireEvent.change(noteField(), { target: { value: "make @A the title" } })
    expect(sendButton().disabled).toBe(false)
    rerender({}, { agentBusy: true })
    expect(sendButton().disabled).toBe(true)
    expect(screen.getByText("You can send once the agent has finished")).toBeTruthy()
  })

  it("says so when no more comments can be drawn", () => {
    renderTray({ side: true })
    act(() => { for (let i = 0; i < MAX_COMMENTS; i++) api.addFrame("intro", [i, 0, 10, 10]) })
    act(() => { api.closeEditor(true) })
    expect(screen.getByText(`${MAX_COMMENTS} comments is the most one request holds. Send or delete some to draw more.`)).toBeTruthy()
  })

  it("sends the request's message to the chat, empties the note, and says it was sent", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    renderTray({ side: true })
    addSaved("intro", "bigger")
    fireEvent.change(noteField(), { target: { value: "overall" } })
    await send()
    expect(ports.submissions).toEqual([{ note: "overall", comments: [{ name: "A", slide: "intro", rect: [10, 20, 300, 200], text: "bigger" }] }])
    expect(ports.told).toEqual([{ text: "[review:20260101-000000-0001]" }])
    expect(api.drafts).toEqual([])
    expect(screen.queryByRole("textbox")).toBeNull()
    if (name === "webui") {
      expect(line()).toBe(SENT)
      expect(screen.queryByRole("button", { name: "Restore the drafts" })).toBeNull()
      act(() => { vi.advanceTimersByTime(SENT_LINE_MS) })
    } else {
      expect(line()).toBe(HANDED)
      expect(screen.getByRole("button", { name: "Restore the drafts" })).toBeTruthy()
      act(() => { vi.advanceTimersByTime(HANDED_LINE_MS - 1) })
      expect(line()).toBe(HANDED)
      act(() => { vi.advanceTimersByTime(1) })
    }
    expect(line()).toBeNull()
    expect(notices()).toEqual([])
    addSaved("sales", "next")
    expect(noteField().value).toBe("")
  })

  it("the after-send line is written into a status region that was there before it", async () => {
    renderTray({ side: true })
    addSaved("intro", "bigger")
    const tray = document.querySelector<HTMLElement>("[data-surface='tray']")!
    const region = within(tray).getByRole("status")
    expect(region.textContent).toBe("")
    await send()
    expect(within(tray).getByRole("status")).toBe(region)
    expect(region.textContent).toBe(name === "webui" ? SENT : HANDED)
  })

  it("stays busy until tellChat resolves", async () => {
    renderTray({ side: true })
    addSaved("intro", "bigger")
    const release = ports.holdTellChat()
    await send()
    expect(sendButton().getAttribute("aria-busy")).toBe("true")
    expect(sendButton().disabled).toBe(true)
    expect(line()).toBeNull()
    await act(async () => { release() })
    expect(sendButton().getAttribute("aria-busy")).toBe("false")
    expect(line()).toBe(name === "webui" ? SENT : HANDED)
  })

  it("a chat that refuses the message: the comments and the note come back, and an error says why, without a button", async () => {
    renderTray({ side: true })
    addSaved("intro", "bigger")
    fireEvent.change(noteField(), { target: { value: "overall" } })
    ports.refuseTellChat("The chat is busy.")
    await send()
    expect(api.drafts.map((d) => [d.name, d.text])).toEqual([["A", "bigger"]])
    expect(noteField().value).toBe("overall")
    expect(line()).toBeNull()
    const notice = document.querySelector("[data-surface-notice]")!
    expect(notice.getAttribute("data-surface-notice")).toBe("error")
    expect(notice.textContent).toContain("Couldn't pass the request to the chat. The chat is busy.")
    expect([...notice.querySelectorAll("button")].map((b) => b.getAttribute("aria-label"))).toEqual(["Dismiss"])
  })

  it("comes back in front of comments drawn since, and the note only into an empty field", async () => {
    renderTray({ side: true })
    addSaved("intro", "first")
    fireEvent.change(noteField(), { target: { value: "overall" } })
    const release = ports.holdTellChat()
    ports.refuseTellChat("No.")
    await send()
    addSaved("sales", "drawn meanwhile")
    fireEvent.change(noteField(), { target: { value: "typed meanwhile" } })
    await act(async () => { release() })
    expect(api.drafts.map((d) => d.text)).toEqual(["first", "drawn meanwhile"])
    expect(noteField().value).toBe("typed meanwhile")
  })

  it("a turn that fails afterwards: the comments come back, the line goes, an error stays until it is closed", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    renderTray({ side: true })
    addSaved("intro", "bigger")
    await send()
    expect(line()).not.toBeNull()
    act(() => { ports.failTurn() })
    expect(api.drafts.map((d) => d.text)).toEqual(["bigger"])
    expect(line()).toBeNull()
    expect(notices()).toEqual([expect.stringContaining("The agent could not process the request. The comments are back in the drafts.")])
    act(() => { vi.advanceTimersByTime(60_000) })
    expect(notices()).toHaveLength(1)
    fireEvent.click(screen.getByRole("button", { name: "Dismiss" }))
    expect(notices()).toEqual([])
  })

  it("restores once per send", async () => {
    renderTray({ side: true })
    addSaved("intro", "bigger")
    await send()
    if (name === "view") {
      fireEvent.click(screen.getByRole("button", { name: "Restore the drafts" }))
      expect(line()).toBeNull()
    } else {
      act(() => { ports.failTurn() })
    }
    expect(api.drafts.map((d) => d.text)).toEqual(["bigger"])
    act(() => { ports.failTurn() })
    expect(api.drafts.map((d) => d.text)).toEqual(["bigger"])
    expect(notices().length).toBeLessThanOrEqual(1)
  })

  it("a turn that fails after the surface is gone writes the comments to their deck's stored drafts", async () => {
    const { unmount } = renderTray({ side: true })
    addSaved("intro", "bigger")
    await send()
    unmount()
    expect(() => ports.failTurn()).not.toThrow()
    if (ports.storage) expect(loadDrafts(ports.storage, "d1").frames.map((d) => d.text)).toEqual(["bigger"])
  })

  it("a request the server refuses keeps the comments and the note, and says why", async () => {
    renderTray({ side: true })
    addSaved("intro", "bigger")
    fireEvent.change(noteField(), { target: { value: "overall" } })
    ports.refuseSubmit("Too many comments.")
    await send()
    expect(api.drafts.map((d) => d.text)).toEqual(["bigger"])
    expect(noteField().value).toBe("overall")
    expect(ports.told).toEqual([])
    expect(notices()).toEqual([expect.stringContaining("Couldn't send the comments. Too many comments.")])
  })
})
