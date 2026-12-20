// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { act, fireEvent, screen, within } from "@testing-library/react"
import { renderWithIntl } from "@/test/renderWithIntl"
import { PORT_SETS, type MemoryPorts } from "@/deck-surface/testing/memoryPorts"
import { NoticeProvider } from "@/deck-surface/ui/Notice"
import { OutlinePanel } from "./OutlinePanel"
import { OutlineProvider, type OutlinePorts } from "./store"

const OUTLINE = [
  "# Deck title",
  "",
  "What the deck is about.",
  "",
  "- [lead] Before any chapter",
  "",
  "## One",
  "",
  "- [a1] Claim A1",
  "  - body: Body A1",
  "- [a2] Claim A2",
  "",
  "## Two",
  "",
  "- [b1] Claim B1",
  "",
  "## Three",
  "",
  "## Four",
  "",
  "## Five",
  "",
  "## Six",
  "",
  "## Seven",
  "",
  "- [g1] Claim G1",
  "",
].join("\n")

const rows = () => [...document.querySelectorAll<HTMLElement>("[data-surface='outline-row']")]
const slugs = () => rows().map((row) => row.dataset.slug)
const row = (slug: string) => rows().find((element) => element.dataset.slug === slug)!
const rowButton = (slug: string) => row(slug).querySelector<HTMLButtonElement>("[data-row-button]")!
const chapterOf = (slug: string) => row(slug).closest<HTMLElement>("[data-surface='outline-chapter']")!.dataset.chapter
const side = () => document.querySelector<HTMLElement>("[data-surface='outline-detail'][data-place='side']")!
const notice = () => document.querySelector<HTMLElement>("[data-surface-notice]")
const key = (init: KeyboardEventInit & { key: string }) => fireEvent.keyDown(document.activeElement ?? document.body, init)
const focus = (element: HTMLElement) => act(() => { element.focus() })
const flush = () => act(async () => { for (let i = 0; i < 10; i++) await Promise.resolve() })

function renderPanel(ports: OutlinePorts, options: { locale?: "en" | "ja"; agentBusy?: boolean; outline?: string } = {}) {
  return renderWithIntl(
    <NoticeProvider>
      <OutlineProvider deckId="d1" outline={options.outline ?? OUTLINE} ports={ports} agentBusy={options.agentBusy ?? false}>
        <OutlinePanel />
      </OutlineProvider>
    </NoticeProvider>,
    { locale: options.locale },
  )
}

/** Each drop place gets a 40 px box in the order drawn, from y = 100; the list is 2000 px tall at y = 0. */
function layOutRows() {
  const box = (top: number, bottom: number) => ({ top, bottom, left: 0, right: 600, width: 600, height: bottom - top, x: 0, y: top, toJSON: () => ({}) }) as DOMRect
  vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockImplementation(function (this: HTMLElement) {
    if (this.dataset.surface === "outline-list") return box(0, 2000)
    const index = [...document.querySelectorAll("[data-drop]")].indexOf(this)
    return index >= 0 ? box(100 + index * 40, 140 + index * 40) : box(0, 0)
  })
}
const grip = (slug: string) => within(row(slug)).getByRole("button", { name: /^Reorder slide/ })
const pointer = (type: "pointerDown" | "pointerMove" | "pointerUp", element: Element, y: number) =>
  fireEvent[type](element, { clientX: 10, clientY: y, button: 0, pointerId: 1 })

describe.each(PORT_SETS)("the outline panel ($name ports)", ({ make }) => {
  let ports: MemoryPorts
  beforeEach(() => { ports = make() })
  afterEach(() => { vi.restoreAllMocks() })

  it("lists the slides by chapter; chapter colours go round six, and slides before the first chapter have none", () => {
    renderPanel(ports.ports)
    expect(slugs()).toEqual(["lead", "a1", "a2", "b1", "g1"])
    expect(screen.getByText(/5 slides/).textContent).toBe("5 slides·7 chapters")
    const chapters = [...document.querySelectorAll<HTMLElement>("[data-surface='outline-chapter']")]
    expect(chapters.map((chapter) => chapter.dataset.chapter ?? null)).toEqual([null, "1", "2", "3", "4", "5", "6", "7"])
    const bands = chapters.map((chapter) => chapter.querySelector("[data-chapter-band]")?.className.match(/bg-chapter-\d/)?.[0] ?? null)
    expect(bands).toEqual([null, "bg-chapter-1", "bg-chapter-2", "bg-chapter-3", "bg-chapter-4", "bg-chapter-5", "bg-chapter-6", "bg-chapter-1"])
    expect(chapterOf("lead")).toBeUndefined()
    expect(screen.getAllByRole("list").length).toBe(8)
    expect(rowButton("lead").getAttribute("aria-current")).toBe("true")
  })

  it("selecting a row shows its detail: where it is, its chapter in the chapter's colour, its claim and fields", () => {
    renderPanel(ports.ports)
    fireEvent.click(rowButton("a2"))
    expect(rowButton("a2").getAttribute("aria-current")).toBe("true")
    expect(rowButton("lead").getAttribute("aria-current")).toBeNull()
    const detail = within(side())
    expect(detail.getByText("3 / 5")).toBeTruthy()
    expect(detail.getByText("One").className).toContain("text-chapter-1")
    expect((detail.getByRole("textbox", { name: "Slide 3 claim" }) as HTMLTextAreaElement).value).toBe("Claim A2")
    expect((detail.getByRole("textbox", { name: "Slide 3 slug" }) as HTMLInputElement).value).toBe("a2")
    // a2 has no fields yet: one button for each.
    expect(detail.getAllByRole("button", { name: /^Add / }).map((button) => button.textContent)).toEqual(["Add body", "Add visual", "Add evidence"])
    fireEvent.click(rowButton("a1"))
    expect((within(side()).getByRole("textbox", { name: "Body" }) as HTMLTextAreaElement).value).toBe("Body A1")
    // The same detail opens under the selected row too (the container query shows one of the two).
    expect(row("a1").querySelector("[data-surface='outline-detail'][data-place='inline']")).not.toBeNull()
    expect(row("a2").querySelector("[data-surface='outline-detail']")).toBeNull()
  })

  it("↑ / ↓ move the selection and the focus; Enter edits the claim on the row, Enter confirms and Esc cancels", () => {
    renderPanel(ports.ports)
    focus(rowButton("a1"))
    key({ key: "ArrowDown" })
    expect(document.activeElement).toBe(rowButton("a2"))
    expect(rowButton("a2").getAttribute("aria-current")).toBe("true")
    key({ key: "ArrowUp" })
    expect(document.activeElement).toBe(rowButton("a1"))

    key({ key: "Enter" })
    const field = row("a1").querySelector<HTMLTextAreaElement>("textarea[name='outline-claim']")!
    expect(document.activeElement).toBe(field)
    fireEvent.change(field, { target: { value: "Edited A1" } })
    fireEvent.keyDown(field, { key: "Enter" })
    expect(document.activeElement).toBe(rowButton("a1"))
    expect(rowButton("a1").textContent).toContain("Edited A1")
    expect(row("a1").querySelector("[data-changed]")).not.toBeNull()
    expect(screen.getByText("2 unsent changed lines")).toBeTruthy()

    key({ key: "Enter" })
    const again = row("a1").querySelector<HTMLTextAreaElement>("textarea[name='outline-claim']")!
    fireEvent.change(again, { target: { value: "Thrown away" } })
    fireEvent.keyDown(again, { key: "Escape" })
    expect(rowButton("a1").textContent).toContain("Edited A1")
  })

  it("⌥↓ / ⌥↑ move a row across a chapter boundary and back, keeping the focus on it", () => {
    renderPanel(ports.ports)
    focus(rowButton("a2"))
    key({ key: "ArrowDown", altKey: true })
    expect(chapterOf("a2")).toBe("2")
    expect(slugs()).toEqual(["lead", "a1", "a2", "b1", "g1"])
    expect(document.activeElement).toBe(rowButton("a2"))
    key({ key: "ArrowUp", altKey: true })
    expect(chapterOf("a2")).toBe("1")
    expect(document.activeElement).toBe(rowButton("a2"))
  })

  it("⌫ deletes the row and focuses the next; the notice's Undo brings it back and focuses it", () => {
    renderPanel(ports.ports)
    focus(rowButton("a1"))
    key({ key: "Backspace" })
    expect(slugs()).toEqual(["lead", "a2", "b1", "g1"])
    expect(document.activeElement).toBe(rowButton("a2"))
    expect(notice()?.textContent).toContain("Deleted “Claim A1”")
    fireEvent.click(within(notice()!).getByRole("button", { name: "Undo" }))
    expect(slugs()).toEqual(["lead", "a1", "a2", "b1", "g1"])
    expect(document.activeElement).toBe(rowButton("a1"))
  })

  it("⌫ with the focus on the body deletes nothing, though a row is selected", () => {
    renderPanel(ports.ports)
    fireEvent.click(rowButton("a1"))
    act(() => { (document.activeElement as HTMLElement | null)?.blur() })
    expect(document.activeElement).toBe(document.body)
    fireEvent.keyDown(document.body, { key: "Backspace" })
    fireEvent.keyDown(document.body, { key: "Delete" })
    expect(slugs()).toEqual(["lead", "a1", "a2", "b1", "g1"])
    expect(notice()).toBeNull()
  })

  it("deleting a chapter shows Undo in the notice, and Undo restores it", () => {
    renderPanel(ports.ports)
    fireEvent.click(screen.getByRole("button", { name: "Delete chapter 2" }))
    expect(chapterOf("b1")).toBe("1")
    expect(notice()?.textContent).toContain("Deleted chapter “Two”")
    fireEvent.click(within(notice()!).getByRole("button", { name: "Undo" }))
    expect(chapterOf("b1")).toBe("2")
  })

  it("⌘Z and ⇧⌘Z step through the history", () => {
    renderPanel(ports.ports)
    focus(rowButton("b1"))
    key({ key: "Delete" })
    expect(slugs()).not.toContain("b1")
    key({ key: "z", metaKey: true })
    expect(slugs()).toContain("b1")
    key({ key: "z", metaKey: true, shiftKey: true })
    expect(slugs()).not.toContain("b1")
  })

  it("⌘S sends from inside a field: the edit is saved, then the chat is told", async () => {
    renderPanel(ports.ports)
    fireEvent.click(rowButton("a1"))
    const claim = within(side()).getByRole("textbox", { name: "Slide 2 claim" })
    focus(claim)
    fireEvent.change(claim, { target: { value: "Sent A1" } })
    fireEvent.keyDown(claim, { key: "s", metaKey: true })
    await flush()
    const calls = ports.calls.filter((call) => call.port === "saveOutline" || call.port === "tellChat")
    expect(calls.map((call) => call.port)).toEqual(["saveOutline", "tellChat"])
    expect(calls[0].args[0]).toBe(OUTLINE.replace("Claim A1", "Sent A1"))
    expect(screen.queryByText(/unsent changed line/)).toBeNull()
  })

  it("the send button says why it waits while the agent works", () => {
    renderPanel(ports.ports, { agentBusy: true })
    fireEvent.click(screen.getByRole("button", { name: "Delete chapter 3" }))
    const send = screen.getByRole("button", { name: /Send changes/ }) as HTMLButtonElement
    expect(send.disabled).toBe(true)
    expect(screen.getByText("Wait until the agent finishes before sending changes")).toBeTruthy()
  })

  it("dragging a row by its grip moves it into another chapter, and onto an empty chapter's end", () => {
    layOutRows()
    renderPanel(ports.ports)
    // Boxes in order: lead, (root end), a1, a2, (One end), b1, (Two end), (Three end), …
    pointer("pointerDown", grip("a1"), 200)
    pointer("pointerMove", grip("a1"), 305)
    expect(row("a1").className).toContain("opacity-40")
    expect(row("b1").querySelector("[data-drop-line='before']")).not.toBeNull()
    pointer("pointerUp", grip("a1"), 305)
    expect(chapterOf("a1")).toBe("2")
    expect(slugs()).toEqual(["lead", "a2", "a1", "b1", "g1"])
    expect(row("a1").className).not.toContain("opacity-40")

    pointer("pointerDown", grip("g1"), 560)
    pointer("pointerMove", grip("g1"), 400)
    expect(document.querySelector("[data-drop-line='chapter-end']")).not.toBeNull()
    pointer("pointerUp", grip("g1"), 400)
    expect(chapterOf("g1")).toBe("3")
    // One step each: two undos put both back.
    key({ key: "z", metaKey: true })
    key({ key: "z", metaKey: true })
    expect(slugs()).toEqual(["lead", "a1", "a2", "b1", "g1"])
    expect(chapterOf("a1")).toBe("1")
  })

  it("Esc cancels a drag and nothing moves", () => {
    layOutRows()
    renderPanel(ports.ports)
    pointer("pointerDown", grip("a1"), 200)
    pointer("pointerMove", grip("a1"), 305)
    fireEvent.keyDown(document, { key: "Escape" })
    expect(document.querySelector("[data-drop-line]")).toBeNull()
    pointer("pointerUp", grip("a1"), 305)
    expect(chapterOf("a1")).toBe("1")
    expect(screen.queryByText(/unsent changed line/)).toBeNull()
  })

  it("the slug field keeps a slug of the wrong shape or a reserved one as a draft, and writes and marks one used twice", () => {
    renderPanel(ports.ports)
    fireEvent.click(rowButton("a2"))
    const slug = within(side()).getByRole("textbox", { name: "Slide 3 slug" }) as HTMLInputElement
    focus(slug)
    fireEvent.change(slug, { target: { value: "Bad Slug" } })
    expect(slug.value).toBe("Bad Slug")
    expect(slug.getAttribute("aria-invalid")).toBe("true")
    expect(within(side()).getByText("Use lowercase letters, digits and hyphens in the slug")).toBeTruthy()
    expect(row("a2")).toBeTruthy()
    fireEvent.change(slug, { target: { value: "defs" } })
    expect(within(side()).getByText("“defs” is a reserved name; choose another slug")).toBeTruthy()
    expect(slugs()).toEqual(["lead", "a1", "a2", "b1", "g1"])
    fireEvent.change(slug, { target: { value: "b1" } })
    expect(slugs()).toEqual(["lead", "a1", "b1", "b1", "g1"])
    expect(within(side()).getByText("Another slide has the slug “b1”")).toBeTruthy()
    expect(rows()[2].querySelector("[data-row-button]")!.getAttribute("aria-describedby")).toBeTruthy()
    fireEvent.change(slug, { target: { value: "a-two" } })
    expect(slugs()).toEqual(["lead", "a1", "a-two", "b1", "g1"])
  })

  it("marks a preamble line read back as a slide or a chapter, and a chapter with no title; what was typed stays", () => {
    renderPanel(ports.ports)
    const preamble = screen.getByRole("textbox", { name: "Preamble" }) as HTMLTextAreaElement
    focus(preamble)
    fireEvent.change(preamble, { target: { value: "What the deck is about.\n- [x] y" } })
    const note = () => document.querySelector("[data-surface='outline-preamble-problems']")
    expect(note()?.textContent).toBe("Read back as a slide or a chapter")
    expect(preamble.value).toBe("What the deck is about.\n- [x] y")
    expect(slugs()).toEqual(["lead", "a1", "a2", "b1", "g1"])
    fireEvent.change(preamble, { target: { value: "## y" } })
    expect(note()?.textContent).toBe("Read back as a slide or a chapter")
    fireEvent.change(preamble, { target: { value: "About ## y and - [x] y" } })
    expect(note()).toBeNull()

    const title = screen.getByRole("textbox", { name: "Chapter 2 title" }) as HTMLTextAreaElement
    focus(title)
    fireEvent.change(title, { target: { value: "" } })
    const chapter = title.closest("[data-surface='outline-chapter-header']")!
    expect(chapter.querySelector("[data-surface='outline-chapter-problems']")?.textContent).toBe("This chapter has no title")
    expect(document.querySelectorAll("[data-surface='outline-chapter-problems']")).toHaveLength(1)
    fireEvent.change(title, { target: { value: "Two again" } })
    expect(document.querySelector("[data-surface='outline-chapter-problems']")).toBeNull()
  })

  it("the Markdown drawer shows the whole text with marks on changed lines; Esc closes it", () => {
    renderPanel(ports.ports)
    const drawer = document.querySelector<HTMLElement>("[data-surface='outline-drawer']")!
    expect(drawer.hasAttribute("inert")).toBe(true)
    focus(rowButton("b1"))
    key({ key: "Backspace" })
    fireEvent.click(screen.getByRole("button", { name: "Markdown" }))
    expect(drawer.hasAttribute("inert")).toBe(false)
    expect(drawer.querySelector("[data-change='del']")?.textContent).toContain("- [b1] Claim B1")
    expect(drawer.textContent).toContain("## Seven")
    key({ key: "Escape" })
    expect(drawer.hasAttribute("inert")).toBe(true)
    expect(document.activeElement).toBe(screen.getByRole("button", { name: "Markdown" }))
  })
})

describe("the outline panel without the ports to edit", () => {
  it("reads and selects, with no field and no edit control", () => {
    renderPanel({})
    expect(document.querySelectorAll("[data-outline-panel] textarea, [data-outline-panel] input")).toHaveLength(0)
    expect(screen.queryByRole("button", { name: /Send changes|Delete|Reorder|Add slide|Add chapter|Undo/ })).toBeNull()
    expect(screen.queryByRole("switch")).toBeNull()
    fireEvent.click(rowButton("a1"))
    expect(within(side()).getByText("Claim A1")).toBeTruthy()
    expect(within(side()).getByText("Body A1")).toBeTruthy()
    expect(within(side()).getByText("a1")).toBeTruthy()
    focus(rowButton("a1"))
    key({ key: "Backspace" })
    key({ key: "ArrowDown", altKey: true })
    expect(slugs()).toEqual(["lead", "a1", "a2", "b1", "g1"])
    expect(screen.getByRole("heading", { name: "Deck title" })).toBeTruthy()
  })
})

describe("the outline panel's words", () => {
  it("in Japanese", () => {
    renderPanel(PORT_SETS[0].make().ports, { locale: "ja" })
    expect(screen.getByText(/スライド 5 枚/).textContent).toBe("スライド 5 枚·7 章")
    fireEvent.click(screen.getByRole("button", { name: "第 3 章を削除" }))
    expect(screen.getByText("未送信の変更 1 行")).toBeTruthy()
    const title = screen.getByRole("textbox", { name: "第 1 章のタイトル" })
    focus(title)
    fireEvent.change(title, { target: { value: "" } })
    expect(screen.getByText("章の題がありません")).toBeTruthy()
    expect(screen.getByRole("button", { name: /変更を送信/ })).toBeTruthy()
    expect(screen.getByRole("switch", { name: "表現を整えてもらう" })).toBeTruthy()
    expect(within(notice()!).getByRole("button", { name: "元に戻す" })).toBeTruthy()
  })
})
