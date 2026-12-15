// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * The player's speaker view: it opens in a window of its own (window.open is faked with a
 * document of its own, as a real pop-up has), follows only the player's frame, and shows the
 * notes as text.
 */

import { afterEach, describe, expect, it, vi } from "vitest"
import { act, fireEvent, screen, within } from "@testing-library/react"
import { renderWithIntl } from "@/test/renderWithIntl"
import { HtmlDeckPlayer, SPEAKER_WINDOW } from "./HtmlDeckPlayer"

const URL_1 = "https://bucket.s3.ap-northeast-1.amazonaws.com/html/d1/abc.html?X-Amz-Signature=1"
const RECEIVER = "#sdpm-receiver?controls=false&progress=false&history=false&transition=none&autoSlide=0&backgroundTransition=none&scrollActivationWidth=false&postMessageEvents=true"

function fakeWindow() {
  const doc = document.implementation.createHTMLDocument("popup")
  const win = {
    document: doc, closed: false, focus: vi.fn(), close: vi.fn(() => { win.closed = true }),
    addEventListener: vi.fn(), removeEventListener: vi.fn(),
  }
  return win
}

function post(source: Window | null, data: unknown) {
  const text = typeof data === "string" ? data : JSON.stringify(data)
  act(() => { window.dispatchEvent(new MessageEvent("message", { data: text, source })) })
}

const call = (method: string, ...args: unknown[]) => JSON.stringify({ method, args })

function openWith(how: "button" | "key") {
  const win = fakeWindow()
  const open = vi.spyOn(window, "open").mockReturnValue(win as unknown as Window)
  renderWithIntl(<HtmlDeckPlayer htmlUrl={URL_1} deckName="Launch" />)
  const frame = screen.getByTitle("HTML deck: Launch") as HTMLIFrameElement
  const calls = vi.spyOn(frame.contentWindow!, "postMessage").mockImplementation(() => {})
  fireEvent.load(frame)
  if (how === "button") fireEvent.click(screen.getByRole("button", { name: "Speaker view" }))
  else fireEvent.keyDown(window, { key: "s" })
  expect(open).toHaveBeenCalledWith("", SPEAKER_WINDOW, "popup,width=1100,height=720")
  return { win, frame, calls, view: within(win.document.body) }
}

describe("HtmlDeckPlayer speaker view", () => {
  afterEach(() => { vi.restoreAllMocks() })

  it.each(["button", "key"] as const)("opens from the %s and asks the deck to report where it is", (how) => {
    const { win, calls, view } = openWith(how)
    expect(win.document.title).toBe("Speaker view: Launch")
    // On load: report where you are, and leave S (reveal.js's own speaker view) to the page.
    expect(calls).toHaveBeenCalledWith(call("configure", { postMessageEvents: true, keyboard: { 83: null } }), "*")
    expect(calls).toHaveBeenCalledWith(call("getSlideNotes"), "*")
    expect(view.getByTestId("speaker-slide").textContent).toBe("Waiting for the deck…")
    // The two slide frames: the same deck in receiver mode, scripts only.
    const frames = win.document.querySelectorAll("iframe")
    expect(frames).toHaveLength(2)
    for (const f of frames) {
      expect(f.getAttribute("src")).toBe(`${URL_1}${RECEIVER}`)
      expect(f.getAttribute("sandbox")).toBe("allow-scripts")
      expect(f.getAttribute("referrerpolicy")).toBe("no-referrer")
    }
  })

  it("follows the deck in the player, and only that frame", () => {
    const { frame, calls, view } = openWith("button")
    post(frame.contentWindow, { namespace: "reveal", eventName: "slidechanged", state: { indexh: 1, indexv: 0 } })
    expect(view.getByTestId("speaker-slide").textContent).toBe("Slide 2")
    expect(calls).toHaveBeenLastCalledWith(call("getSlideNotes"), "*")

    // Another window, a string that is not JSON, another namespace: ignored.
    post(window, { namespace: "reveal", eventName: "slidechanged", state: { indexh: 7, indexv: 0 } })
    post(frame.contentWindow, "slidechanged")
    post(frame.contentWindow, { namespace: "x", eventName: "slidechanged", state: { indexh: 5, indexv: 0 } })
    expect(view.getByTestId("speaker-slide").textContent).toBe("Slide 2")
  })

  it("shows the notes as text, never as the author's HTML", () => {
    const { win, frame, view } = openWith("button")
    post(frame.contentWindow, {
      namespace: "reveal", eventName: "callback", method: "getSlideNotes", state: { indexh: 0, indexv: 0 },
      result: '<p>Say <b>hi</b></p><img src="x" onerror="window.pwned=1"><script>window.pwned=2</script>',
    })
    const notes = view.getByTestId("speaker-notes")
    expect(notes.textContent).toBe("Say hi")
    expect(notes.querySelector("b, img, script, p")).toBeNull()
    expect(win.document.querySelector("img")).toBeNull()
    expect((window as unknown as { pwned?: number }).pwned).toBeUndefined()
    // The same answer from another window is not taken.
    post(window, { namespace: "reveal", eventName: "callback", method: "getSlideNotes", result: "forged" })
    expect(notes.textContent).toBe("Say hi")
  })

  it("its keys and buttons move the deck in the player", () => {
    const { win, calls } = openWith("button")
    // The fake window's document has no window of its own, so events are made here.
    const key = (k: string) => act(() => { win.document.body.dispatchEvent(new KeyboardEvent("keydown", { key: k, bubbles: true })) })
    key("ArrowRight")
    expect(calls).toHaveBeenLastCalledWith(call("next"), "*")
    key("ArrowLeft")
    expect(calls).toHaveBeenLastCalledWith(call("prev"), "*")
    calls.mockClear()
    const previous = [...win.document.querySelectorAll("button")].find((b) => b.textContent === "Previous")!
    act(() => { previous.dispatchEvent(new MouseEvent("click", { bubbles: true })) })
    expect(calls).toHaveBeenLastCalledWith(call("prev"), "*")
  })

  it("S in a text field types; a blocked pop-up opens nothing", () => {
    const open = vi.spyOn(window, "open").mockReturnValue(null)
    renderWithIntl(<><input aria-label="field" /><HtmlDeckPlayer htmlUrl={URL_1} /></>)
    fireEvent.keyDown(screen.getByLabelText("field"), { key: "s" })
    fireEvent.keyDown(window, { key: "s", ctrlKey: true })
    expect(open).not.toHaveBeenCalled()
    fireEvent.click(screen.getByRole("button", { name: "Speaker view" }))
    expect(open).toHaveBeenCalledTimes(1)
    expect(document.querySelectorAll("iframe")).toHaveLength(1)
  })

  it("opens with the latest URL, and keeps its frames for a re-signed one", () => {
    const win = fakeWindow()
    vi.spyOn(window, "open").mockReturnValue(win as unknown as Window)
    const signed2 = URL_1.replace("Signature=1", "Signature=2")
    const { rerender } = renderWithIntl(<HtmlDeckPlayer htmlUrl={URL_1} />)
    rerender(<HtmlDeckPlayer htmlUrl={signed2} />)
    // The player keeps its loaded deck; the speaker view opens with the fresh signature.
    expect(screen.getByTitle("HTML deck").getAttribute("src")).toBe(URL_1)
    fireEvent.click(screen.getByRole("button", { name: "Speaker view" }))
    const srcs = () => [...win.document.querySelectorAll("iframe")].map((f) => f.getAttribute("src"))
    expect(srcs()).toEqual([`${signed2}${RECEIVER}`, `${signed2}${RECEIVER}`])

    // Re-signed again while open: the frames stay. A new build: they load it.
    rerender(<HtmlDeckPlayer htmlUrl={URL_1.replace("Signature=1", "Signature=3")} />)
    expect(srcs()).toEqual([`${signed2}${RECEIVER}`, `${signed2}${RECEIVER}`])
    const build2 = "https://bucket.s3.ap-northeast-1.amazonaws.com/html/d1/def.html?X-Amz-Signature=4"
    rerender(<HtmlDeckPlayer htmlUrl={build2} />)
    expect(srcs()).toEqual([`${build2}${RECEIVER}`, `${build2}${RECEIVER}`])
  })

  it("a leftover window gone to another site is replaced by a new one", () => {
    const stale = { closed: false, close: vi.fn(() => { stale.closed = true }) }
    // A cross-origin window: its document cannot be read.
    Object.defineProperty(stale, "document", { get() { throw new DOMException("Blocked", "SecurityError") } })
    const fresh = fakeWindow()
    const open = vi.spyOn(window, "open")
      .mockReturnValueOnce(stale as unknown as Window)
      .mockReturnValueOnce(fresh as unknown as Window)
    renderWithIntl(<HtmlDeckPlayer htmlUrl={URL_1} deckName="Launch" />)
    fireEvent.click(screen.getByRole("button", { name: "Speaker view" }))
    expect(stale.close).toHaveBeenCalled()
    expect(open).toHaveBeenCalledTimes(2)
    expect(open.mock.calls[1][1]).toMatch(new RegExp(`^${SPEAKER_WINDOW}-`))
    expect(fresh.document.title).toBe("Speaker view: Launch")
    expect(fresh.document.querySelectorAll("iframe")).toHaveLength(2)
  })

  it("closes with the player", () => {
    const win = fakeWindow()
    vi.spyOn(window, "open").mockReturnValue(win as unknown as Window)
    const { unmount } = renderWithIntl(<HtmlDeckPlayer htmlUrl={URL_1} />)
    fireEvent.click(screen.getByRole("button", { name: "Speaker view" }))
    unmount()
    expect(win.close).toHaveBeenCalled()
  })
})
