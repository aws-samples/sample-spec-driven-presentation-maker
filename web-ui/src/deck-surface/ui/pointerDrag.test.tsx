// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0

import { beforeEach, describe, expect, it, vi } from "vitest"
import { fireEvent, render, screen } from "@testing-library/react"
import { usePointerDrag, type PointerDragOptions } from "./pointerDrag"

const calls: string[] = []
const options: PointerDragOptions = {
  onStart: (p) => { calls.push(`start ${p.dx},${p.dy}`) },
  onMove: (p) => { calls.push(`move ${p.y}`) },
  onEnd: (p) => { calls.push(`end ${p.y}`) },
  onCancel: () => { calls.push("cancel") },
}

function Grip() {
  const drag = usePointerDrag(options)
  return <button type="button" onPointerDown={drag.onPointerDown} data-dragging={drag.dragging || undefined}>grip</button>
}

function setup() {
  render(<Grip />)
  const grip = screen.getByRole("button")
  const capture = vi.fn()
  Object.assign(grip, { setPointerCapture: capture, hasPointerCapture: () => false, releasePointerCapture: vi.fn() })
  return { grip, capture }
}
const down = (el: Element, y: number) => fireEvent.pointerDown(el, { clientX: 0, clientY: y, button: 0, pointerId: 1 })
const move = (el: Element, y: number) => fireEvent.pointerMove(el, { clientX: 0, clientY: y, pointerId: 1 })
const up = (el: Element, y: number) => fireEvent.pointerUp(el, { clientX: 0, clientY: y, pointerId: 1 })

describe("a pointer drag", () => {
  beforeEach(() => { calls.length = 0 })

  it("captures the pointer, starts after 4 px and ends on pointerup", () => {
    const { grip, capture } = setup()
    down(grip, 100)
    expect(capture).toHaveBeenCalledWith(1)
    move(grip, 103)
    expect(calls).toEqual([])
    move(grip, 104)
    expect(grip.dataset.dragging).toBe("true")
    move(grip, 120)
    up(grip, 121)
    expect(calls).toEqual(["start 0,4", "move 104", "move 120", "end 121"])
    expect(grip.dataset.dragging).toBeUndefined()
    // Over: later moves do nothing.
    move(grip, 200)
    expect(calls).toHaveLength(4)
  })

  it("a press without moving is not a drag", () => {
    const { grip } = setup()
    down(grip, 100)
    up(grip, 101)
    expect(calls).toEqual([])
  })

  it.each([
    ["Esc", (el: Element) => fireEvent.keyDown(el, { key: "Escape" })],
    ["pointercancel", (el: Element) => fireEvent.pointerCancel(el, { pointerId: 1 })],
    ["a lost capture", (el: Element) => fireEvent(el, new Event("lostpointercapture"))],
  ])("%s cancels it", (_name, cancel) => {
    const { grip } = setup()
    down(grip, 100)
    move(grip, 110)
    cancel(grip)
    up(grip, 120)
    expect(calls).toEqual(["start 0,10", "move 110", "cancel"])
  })

  it("only the primary button starts one", () => {
    const { grip, capture } = setup()
    fireEvent.pointerDown(grip, { clientX: 0, clientY: 0, button: 2, pointerId: 1 })
    move(grip, 50)
    expect(capture).not.toHaveBeenCalled()
    expect(calls).toEqual([])
  })
})
