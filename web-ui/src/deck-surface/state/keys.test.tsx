// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0

import { afterEach, describe, expect, it, vi } from "vitest"
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react"
import { useRef } from "react"
import { SurfaceKeysProvider, useSurfaceKeys, type SurfaceKeyHandler } from "./keys"

function Taker({ name, handler, enabled }: { name: string; handler: SurfaceKeyHandler; enabled?: boolean }) {
  useSurfaceKeys(handler, { enabled })
  return <button>{name}</button>
}

function Surface({ handlers, enabled = true, takerEnabled }: { handlers: SurfaceKeyHandler[]; enabled?: boolean; takerEnabled?: boolean }) {
  const root = useRef<HTMLDivElement>(null)
  return (
    <>
      <div ref={root}>
        <SurfaceKeysProvider root={root} enabled={enabled}>
          {handlers.map((handler, i) => <Taker key={i} name={`in ${i}`} handler={handler} enabled={takerEnabled} />)}
        </SurfaceKeysProvider>
      </div>
      <input aria-label="outside" />
    </>
  )
}

afterEach(cleanup)

describe("the surface's keys", () => {
  it("one document listener for the surface, whatever the number of handlers", () => {
    const spy = vi.spyOn(document, "addEventListener")
    render(<Surface handlers={[vi.fn(), vi.fn(), vi.fn()]} />)
    expect(spy.mock.calls.filter(([type]) => type === "keydown")).toHaveLength(1)
    spy.mockRestore()
  })

  it("runs the handlers in order until one prevents the default", () => {
    const seen: string[] = []
    const first: SurfaceKeyHandler = ({ event }) => { seen.push("first"); if (event.key === "x") event.preventDefault() }
    const second: SurfaceKeyHandler = () => { seen.push("second") }
    render(<Surface handlers={[first, second]} />)
    fireEvent.keyDown(document.body, { key: "a" })
    expect(seen).toEqual(["first", "second"])
    seen.length = 0
    fireEvent.keyDown(document.body, { key: "x" })
    expect(seen).toEqual(["first"])
  })

  it("takes a key with the focus inside the root (with the element) or on the body (null), not elsewhere", () => {
    const handler = vi.fn<SurfaceKeyHandler>()
    render(<Surface handlers={[handler]} />)
    const inside = screen.getByRole("button", { name: "in 0" })
    act(() => { inside.focus() })
    fireEvent.keyDown(inside, { key: "a" })
    expect(handler.mock.calls[0][0].active).toBe(inside)
    act(() => { inside.blur() })
    fireEvent.keyDown(document.body, { key: "a" })
    expect(handler.mock.calls[1][0].active).toBeNull()
    const outside = screen.getByRole("textbox", { name: "outside" })
    act(() => { outside.focus() })
    fireEvent.keyDown(outside, { key: "a" })
    expect(handler).toHaveBeenCalledTimes(2)
  })

  it("takes nothing while the surface is off screen or collapsed, nor for a handler not enabled", () => {
    const handler = vi.fn<SurfaceKeyHandler>()
    const view = render(<Surface handlers={[handler]} enabled={false} />)
    fireEvent.keyDown(document.body, { key: "a" })
    view.rerender(<Surface handlers={[handler]} takerEnabled={false} />)
    fireEvent.keyDown(document.body, { key: "a" })
    expect(handler).not.toHaveBeenCalled()
    view.rerender(<Surface handlers={[handler]} />)
    fireEvent.keyDown(document.body, { key: "a" })
    expect(handler).toHaveBeenCalledTimes(1)
  })

  it("a handler without the surface listens by itself, inside any surface root or on the body", () => {
    const handler = vi.fn<SurfaceKeyHandler>()
    render(<><div data-deck-surface=""><Taker name="alone" handler={handler} /></div><input aria-label="outside" /></>)
    fireEvent.keyDown(document.body, { key: "a" })
    fireEvent.keyDown(screen.getByRole("button", { name: "alone" }), { key: "a" })
    fireEvent.keyDown(screen.getByRole("textbox", { name: "outside" }), { key: "a" })
    expect(handler).toHaveBeenCalledTimes(2)
  })
})
