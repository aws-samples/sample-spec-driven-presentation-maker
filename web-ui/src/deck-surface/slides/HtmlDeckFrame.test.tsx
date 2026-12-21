// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * The HTML deck's player: the deck isolated in its sandbox, kept across a re-signed URL,
 * moved by reveal.js calls, and heard only from its own frame.
 */

import { createRef } from "react"
import { afterEach, describe, expect, it, vi } from "vitest"
import { act, fireEvent, screen } from "@testing-library/react"
import { renderWithIntl } from "@/test/renderWithIntl"
import { HtmlDeckFrame, deckUrlAtSlide, type HtmlDeckFrameHandle, type HtmlDeckFrameProps } from "./HtmlDeckFrame"

const URL_1 = "https://bucket.s3.ap-northeast-1.amazonaws.com/html/d1/abc.html?X-Amz-Signature=1"
const URL_2 = "https://bucket.s3.ap-northeast-1.amazonaws.com/html/d1/def.html?X-Amz-Signature=3"
const build = (url: string) => url.split("?")[0]
const call = (method: string, ...args: unknown[]) => JSON.stringify({ method, args })

function Frame(props: Partial<HtmlDeckFrameProps>) {
  const src = props.src ?? URL_1
  return <HtmlDeckFrame build={build(src)} {...props} src={src} />
}

function post(source: Window | null, data: unknown) {
  act(() => { window.dispatchEvent(new MessageEvent("message", { data: JSON.stringify(data), source })) })
}

describe("HtmlDeckFrame", () => {
  afterEach(() => { vi.useRealTimers(); vi.restoreAllMocks() })

  it("isolates the deck: exact sandbox and allow attributes, never allow-same-origin", () => {
    renderWithIntl(<Frame title="Launch" />)

    const frame = screen.getByTitle("HTML deck: Launch") as HTMLIFrameElement
    expect(frame.getAttribute("sandbox")).toBe("allow-scripts allow-popups allow-popups-to-escape-sandbox")
    expect(frame.getAttribute("allow")).toBe("fullscreen *")
    expect(frame.getAttribute("referrerpolicy")).toBe("no-referrer")
    expect(frame.getAttribute("src")).toBe(URL_1)
    const tokens = frame.getAttribute("sandbox")!.split(/\s+/)
    expect(tokens).not.toContain("allow-same-origin")
    expect(tokens).not.toContain("allow-modals")
    expect(tokens.filter((t) => t.startsWith("allow-top-navigation"))).toEqual([])
  })

  it("keeps the loaded deck when only the signature changes, reloads on a new build", () => {
    const { rerender } = renderWithIntl(<Frame />)
    rerender(<Frame src={URL_1.replace("Signature=1", "Signature=2")} />)
    expect(screen.getByTitle("HTML deck").getAttribute("src")).toBe(URL_1)

    rerender(<Frame src={URL_2} />)
    expect(screen.getByTitle("HTML deck").getAttribute("src")).toBe(URL_2)
  })

  it("opens at the requested slide and keeps it across a re-signed URL", () => {
    const { rerender } = renderWithIntl(<Frame slide={{ index: 2, seq: 1 }} />)
    expect(screen.getByTitle("HTML deck").getAttribute("src")).toBe(`${URL_1}#/2`)

    rerender(<Frame src={URL_1.replace("Signature=1", "Signature=2")} slide={{ index: 2, seq: 1 }} />)
    expect(screen.getByTitle("HTML deck").getAttribute("src")).toBe(`${URL_1}#/2`)
  })

  it("moves a loaded deck with reveal.js's postMessage API, an unloaded one through the URL", () => {
    const { rerender } = renderWithIntl(<Frame />)
    const frame = screen.getByTitle("HTML deck") as HTMLIFrameElement

    rerender(<Frame slide={{ index: 3, seq: 1 }} />)
    expect(frame.getAttribute("src")).toBe(`${URL_1}#/3`)

    fireEvent.load(frame)
    const posted = vi.spyOn(frame.contentWindow!, "postMessage").mockImplementation(() => {})
    rerender(<Frame slide={{ index: 3, seq: 2 }} />)
    expect(posted).toHaveBeenCalledWith(call("slide", 3), "*")
    expect(frame.getAttribute("src")).toBe(`${URL_1}#/3`)

    rerender(<Frame slide={{ index: 0, seq: 3 }} />)
    expect(posted).toHaveBeenLastCalledWith(call("slide", 0), "*")
  })

  it("after each load asks the deck, every 250 ms up to 40 times, to report and to leave S alone", () => {
    vi.useFakeTimers()
    const loaded = vi.fn()
    renderWithIntl(<Frame onLoad={loaded} />)
    const frame = screen.getByTitle("HTML deck") as HTMLIFrameElement
    const posted = vi.spyOn(frame.contentWindow!, "postMessage").mockImplementation(() => {})
    const configure = call("configure", { postMessageEvents: true, keyboard: { 83: null } })
    const asks = () => posted.mock.calls.filter(([m]) => m === configure).length

    fireEvent.load(frame)
    expect(loaded).toHaveBeenCalledTimes(1)
    expect(posted).toHaveBeenCalledWith(configure, "*")
    expect(posted).toHaveBeenCalledWith(call("getSlideNotes"), "*")
    act(() => { vi.advanceTimersByTime(250 * 60) })
    expect(asks()).toBe(40)

    // A reload starts over, and an answer stops the asking.
    posted.mockClear()
    fireEvent.load(frame)
    expect(loaded).toHaveBeenCalledTimes(2)
    post(frame.contentWindow, { namespace: "reveal", eventName: "ready", state: { indexh: 0, indexv: 0 } })
    act(() => { vi.advanceTimersByTime(250 * 10) })
    expect(asks()).toBe(1)
  })

  it("says where the deck is when that changes, and the notes as text, from its own frame only", () => {
    const onState = vi.fn()
    const onNotes = vi.fn()
    renderWithIntl(<Frame onState={onState} onNotes={onNotes} />)
    const frame = screen.getByTitle("HTML deck") as HTMLIFrameElement

    post(frame.contentWindow, { namespace: "reveal", eventName: "slidechanged", state: { indexh: 1, indexv: 0 } })
    post(frame.contentWindow, { namespace: "reveal", eventName: "fragmentshown", state: { indexh: 1, indexv: 0 } })
    expect(onState.mock.calls).toEqual([[{ indexh: 1, indexv: 0 }]])

    post(frame.contentWindow, { namespace: "reveal", eventName: "callback", method: "getSlideNotes", result: "<p>Say <b>hi</b></p>" })
    expect(onNotes).toHaveBeenLastCalledWith("Say hi")

    post(window, { namespace: "reveal", eventName: "slidechanged", state: { indexh: 7, indexv: 0 } })
    post(window, { namespace: "reveal", eventName: "callback", method: "getSlideNotes", result: "forged" })
    expect(onState).toHaveBeenCalledTimes(1)
    expect(onNotes).toHaveBeenCalledTimes(1)
  })

  it("tells a narrated deck it runs here, and opens the speaker view on its S from its own frame only", () => {
    const onSpeaker = vi.fn()
    const { rerender } = renderWithIntl(<Frame onSpeaker={onSpeaker} />)
    const frame = screen.getByTitle("HTML deck") as HTMLIFrameElement
    const posted = vi.spyOn(frame.contentWindow!, "postMessage").mockImplementation(() => {})

    fireEvent.load(frame)
    expect(posted).toHaveBeenCalledWith(JSON.stringify({ namespace: "sdpm-host", host: "web-ui", fullscreen: false }), "*")
    post(frame.contentWindow, { namespace: "sdpm", event: "speaker-view" })
    expect(onSpeaker).toHaveBeenCalledTimes(1)
    post(window, { namespace: "sdpm", event: "speaker-view" })
    expect(onSpeaker).toHaveBeenCalledTimes(1)

    // Present has its own full screen button.
    posted.mockClear()
    rerender(<Frame onSpeaker={onSpeaker} ownFullscreen />)
    fireEvent.load(frame)
    expect(posted).toHaveBeenCalledWith(JSON.stringify({ namespace: "sdpm-host", host: "web-ui", fullscreen: true }), "*")
  })

  it("its handle calls into the deck, focuses it and puts it full screen", () => {
    const handle = createRef<HtmlDeckFrameHandle>()
    renderWithIntl(<Frame ref={handle} />)
    const frame = screen.getByTitle("HTML deck") as HTMLIFrameElement
    const posted = vi.spyOn(frame.contentWindow!, "postMessage").mockImplementation(() => {})

    handle.current!.call("next")
    expect(posted).toHaveBeenLastCalledWith(call("next"), "*")
    handle.current!.focus()
    expect(document.activeElement).toBe(frame)
    const full = vi.fn().mockResolvedValue(undefined)
    frame.requestFullscreen = full
    handle.current!.requestFullscreen()
    expect(full).toHaveBeenCalled()
  })
})

describe("deckUrlAtSlide", () => {
  it("adds a reveal.js slide fragment without touching the signed query", () => {
    expect(deckUrlAtSlide(URL_1, 4)).toBe(`${URL_1}#/4`)
    expect(deckUrlAtSlide(`${URL_1}#/4`, 1)).toBe(`${URL_1}#/1`)
    expect(deckUrlAtSlide(`${URL_1}#/4`, 0)).toBe(URL_1)
    expect(deckUrlAtSlide(URL_1, undefined)).toBe(URL_1)
  })
})
