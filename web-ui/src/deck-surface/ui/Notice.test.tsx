// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { act, fireEvent, screen } from "@testing-library/react"
import { createRef } from "react"
import { renderWithIntl } from "@/test/renderWithIntl"
import { NoticeProvider, unseenNotify, useNotice, type NoticeHandle, type Notify } from "./Notice"

let notify: Notify
const setNotify = (value: Notify) => { notify = value }
function Capture() {
  setNotify(useNotice())
  return null
}

function renderSurface(locale: "en" | "ja" = "en") {
  const handle = createRef<NoticeHandle>()
  const view = renderWithIntl(
    <div data-testid="root">
      <NoticeProvider ref={handle}>
        <button type="button">inside the surface</button>
        <Capture />
      </NoticeProvider>
    </div>,
    { locale },
  )
  return { ...view, handle }
}

const shown = () => [...document.querySelectorAll<HTMLElement>("[data-surface-notice]")]
const texts = () => shown().map(el => el.querySelector("span")?.textContent)

describe("the surface's notice", () => {
  beforeEach(() => { vi.useFakeTimers() })
  afterEach(() => { vi.useRealTimers() })

  it("is drawn inside the surface's root, after its content, and takes no focus", () => {
    renderSurface()
    const inside = screen.getByRole("button", { name: "inside the surface" })
    inside.focus()
    act(() => { notify({ kind: "info", text: "Saved" }) })
    const stack = document.querySelector("[data-surface-notices]")!
    expect(screen.getByTestId("root").lastElementChild).toBe(stack.parentElement)
    expect(stack.contains(shown()[0])).toBe(true)
    expect(document.activeElement).toBe(inside)
  })

  it("adds nothing to the document but the live regions while there is nothing to say", () => {
    renderSurface()
    const root = screen.getByTestId("root")
    expect(root.childElementCount).toBe(2)
    act(() => { notify({ kind: "info", text: "Saved" }) })
    expect(root.childElementCount).toBe(3)
    act(() => { vi.advanceTimersByTime(4000) })
    expect(root.childElementCount).toBe(2)
  })

  it("reads info and success out of a status region and an error out of an alert region, both there before any notice", () => {
    renderSurface()
    const status = screen.getByRole("status")
    const alert = screen.getByRole("alert")
    expect([status.textContent, alert.textContent]).toEqual(["", ""])
    act(() => { notify({ kind: "info", text: "i" }); notify({ kind: "success", text: "s" }); notify({ kind: "error", text: "e" }) })
    expect([screen.getByRole("status"), screen.getByRole("alert")]).toEqual([status, alert])
    expect([status.textContent, alert.textContent]).toEqual(["s", "e"])
    // The rows on screen are not read a second time.
    expect(shown().map(el => [el.dataset.surfaceNotice, el.getAttribute("role"), el.dataset.surface])).toEqual([["info", null, "notice"], ["success", null, "notice"], ["error", null, "notice"]])
  })

  it("reads the same words again for a second notice", () => {
    renderSurface()
    act(() => { notify({ kind: "info", text: "Saved" }) })
    const first = screen.getByRole("status").firstElementChild
    act(() => { notify({ kind: "info", text: "Saved" }) })
    expect(screen.getByRole("status").textContent).toBe("Saved")
    expect(screen.getByRole("status").firstElementChild).not.toBe(first)
  })

  it("leaves after 4 s without a button, 6 s with one, and at the time it was given", () => {
    renderSurface()
    act(() => {
      notify({ kind: "info", text: "plain" })
      notify({ kind: "info", text: "with a button", action: { label: "Undo", run: () => {} } })
      notify({ kind: "success", text: "long", duration: 20000 })
    })
    act(() => { vi.advanceTimersByTime(3999) })
    expect(texts()).toEqual(["plain", "with a button", "long"])
    act(() => { vi.advanceTimersByTime(1) })
    expect(texts()).toEqual(["with a button", "long"])
    act(() => { vi.advanceTimersByTime(2000) })
    expect(texts()).toEqual(["long"])
    act(() => { vi.advanceTimersByTime(14000) })
    expect(texts()).toEqual([])
  })

  it("an error stays until it is closed with × or by the caller", () => {
    renderSurface()
    let dismiss = () => {}
    act(() => { notify({ kind: "error", text: "first" }); dismiss = notify({ kind: "error", text: "second" }) })
    act(() => { vi.advanceTimersByTime(60_000) })
    expect(texts()).toEqual(["first", "second"])
    fireEvent.click(screen.getAllByRole("button", { name: "Dismiss" })[0])
    expect(texts()).toEqual(["second"])
    act(() => { dismiss() })
    expect(texts()).toEqual([])
  })

  it("the button runs the action and closes the notice", () => {
    renderSurface()
    const run = vi.fn()
    const onClose = vi.fn()
    act(() => { notify({ kind: "info", text: "Deleted A", action: { label: "Undo", run }, onClose }) })
    fireEvent.click(screen.getByRole("button", { name: "Undo" }))
    expect(run).toHaveBeenCalledTimes(1)
    expect(onClose).toHaveBeenCalledTimes(1)
    expect(texts()).toEqual([])
  })

  it("shows at most three, the newest at the bottom; the one pushed out is closed", () => {
    renderSurface()
    const closed: string[] = []
    act(() => {
      for (const text of ["1", "2", "3", "4"]) notify({ kind: "info", text, onClose: () => closed.push(text) })
    })
    expect(texts()).toEqual(["2", "3", "4"])
    expect(closed).toEqual(["1"])
  })

  it("onClose runs once, whatever takes the notice away", () => {
    const { unmount } = renderSurface()
    const onClose = vi.fn()
    let dismiss = () => {}
    act(() => { dismiss = notify({ kind: "info", text: "timed", onClose }) })
    act(() => { vi.advanceTimersByTime(4000) })
    act(() => { dismiss() })
    expect(onClose).toHaveBeenCalledTimes(1)

    const left = vi.fn()
    act(() => { notify({ kind: "error", text: "still up", onClose: left }) })
    unmount()
    expect(left).toHaveBeenCalledTimes(1)
  })

  it("does not leave while the pointer is on it or focus is in it; its time starts over afterwards", () => {
    renderSurface()
    act(() => { notify({ kind: "info", text: "Deleted A", action: { label: "Undo", run: () => {} } }) })
    const row = shown()[0]
    act(() => { vi.advanceTimersByTime(5000) })
    fireEvent.pointerEnter(row)
    act(() => { vi.advanceTimersByTime(60_000) })
    expect(texts()).toEqual(["Deleted A"])
    fireEvent.pointerLeave(row)
    act(() => { vi.advanceTimersByTime(5999) })
    expect(texts()).toEqual(["Deleted A"])

    act(() => { screen.getByRole("button", { name: "Undo" }).focus() })
    act(() => { vi.advanceTimersByTime(60_000) })
    expect(texts()).toEqual(["Deleted A"])
    act(() => { screen.getByRole("button", { name: "inside the surface" }).focus() })
    act(() => { vi.advanceTimersByTime(6000) })
    expect(texts()).toEqual([])
  })

  it("a part above the surface reaches the notice through the provider's handle", () => {
    const { handle } = renderSurface()
    act(() => { handle.current!.notify({ kind: "success", text: "from above" }) })
    expect(texts()).toEqual(["from above"])
  })

  it("its own words follow the language", () => {
    renderSurface("ja")
    act(() => { notify({ kind: "error", text: "保存できませんでした" }) })
    expect(screen.getByRole("button", { name: "閉じる" })).not.toBeNull()
  })

  it("outside a provider nothing is shown, and the notice still ends: at its time, or when taken away", () => {
    renderWithIntl(<Capture />)
    expect(notify).toBe(unseenNotify)
    const timed = vi.fn()
    notify({ kind: "info", text: "unseen", onClose: timed })
    vi.advanceTimersByTime(3999)
    expect(timed).not.toHaveBeenCalled()
    vi.advanceTimersByTime(1)
    expect(timed).toHaveBeenCalledTimes(1)

    const taken = vi.fn()
    const dismiss = notify({ kind: "error", text: "unseen", onClose: taken })
    vi.advanceTimersByTime(60_000)
    expect(taken).not.toHaveBeenCalled()
    dismiss()
    dismiss()
    expect(taken).toHaveBeenCalledTimes(1)
    expect(shown()).toEqual([])
  })
})
