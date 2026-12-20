// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0

import { afterAll, beforeAll, describe, expect, it, vi } from "vitest"
import { fireEvent, render, screen } from "@testing-library/react"
import { Menu } from "./Menu"

/**
 * jsdom has no Popover API: what the browser does is stood in for here — a popover's
 * show/hide with its `toggle` event, and a click on a `popovertarget` button. jsdom draws a
 * popover as hidden (nothing in it takes the focus), so a shown one is displayed inline.
 */
const open = new WeakSet<HTMLElement>()
function toggle(el: HTMLElement, show: boolean) {
  if (open.has(el) === show) return
  if (show) open.add(el)
  else open.delete(el)
  el.style.display = show ? "block" : ""
  el.dispatchEvent(Object.assign(new Event("toggle"), { newState: show ? "open" : "closed" }))
}
const invoker = (e: MouseEvent) => {
  const id = (e.target as HTMLElement).closest("[popovertarget]")?.getAttribute("popovertarget")
  const el = id ? document.getElementById(id) : null
  if (el) toggle(el, !open.has(el))
}
beforeAll(() => {
  Object.assign(HTMLElement.prototype, {
    showPopover(this: HTMLElement) { toggle(this, true) },
    hidePopover(this: HTMLElement) { toggle(this, false) },
  })
  document.addEventListener("click", invoker)
})
afterAll(() => {
  document.removeEventListener("click", invoker)
  const proto = HTMLElement.prototype as unknown as Record<string, unknown>
  delete proto.showPopover
  delete proto.hidePopover
})

function mount() {
  const withNotes = vi.fn()
  const without = vi.fn()
  render(
    <Menu label="Download PPTX" items={[
      { id: "a", label: "With speaker notes", enabled: true, run: withNotes },
      { id: "b", label: "Without speaker notes", enabled: true, run: without },
    ]}>
      PPTX
    </Menu>,
  )
  return { withNotes, without, button: screen.getByRole("button", { name: "Download PPTX" }), menu: screen.getByRole("menu", { hidden: true }) }
}

describe("Menu", () => {
  it("is a popover menu that the button opens, its first item focused", () => {
    const { button, menu } = mount()
    expect(button.getAttribute("aria-haspopup")).toBe("menu")
    expect(menu.getAttribute("popover")).toBe("auto")
    expect(button.getAttribute("aria-expanded")).toBe("false")
    fireEvent.click(button)
    expect(button.getAttribute("aria-expanded")).toBe("true")
    expect(document.activeElement?.textContent).toBe("With speaker notes")
  })

  it("↑ and ↓ move between the items, Esc closes it and goes back to the button", () => {
    const { button, menu } = mount()
    fireEvent.click(button)
    fireEvent.keyDown(menu, { key: "ArrowDown" })
    expect(document.activeElement?.textContent).toBe("Without speaker notes")
    fireEvent.keyDown(menu, { key: "ArrowDown" })
    expect(document.activeElement?.textContent).toBe("With speaker notes")
    fireEvent.keyDown(menu, { key: "ArrowUp" })
    expect(document.activeElement?.textContent).toBe("Without speaker notes")
    fireEvent.keyDown(menu, { key: "Escape" })
    expect(button.getAttribute("aria-expanded")).toBe("false")
    expect(document.activeElement).toBe(button)
  })

  it("an item runs once and closes the menu; an item not enabled does nothing", () => {
    const { button, withNotes } = mount()
    fireEvent.click(button)
    fireEvent.click(screen.getByRole("menuitem", { name: "With speaker notes" }))
    expect(withNotes).toHaveBeenCalledTimes(1)
    expect(button.getAttribute("aria-expanded")).toBe("false")

    const run = vi.fn()
    render(<Menu label="Other" items={[{ id: "x", label: "Off", enabled: false, run }]}>X</Menu>)
    const off = screen.getByRole("menuitem", { name: "Off", hidden: true })
    expect(off.getAttribute("aria-disabled")).toBe("true")
    fireEvent.click(off)
    expect(run).not.toHaveBeenCalled()
  })
})
