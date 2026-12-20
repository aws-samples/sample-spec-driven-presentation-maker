// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * What check_specs says, in the outline (CheckFindings.tsx, findings.ts): the grouping, the
 * chips, the marks, the detail, and "Outline looks good".
 */

import { describe, expect, it, vi } from "vitest"
import { act, fireEvent, screen, within } from "@testing-library/react"
import { renderWithIntl } from "@/test/renderWithIntl"
import type { DeckPorts, SpecCheck } from "@/deck-surface/ports"
import { NoticeProvider } from "@/deck-surface/ui/Notice"
import { groupFindings, splitFinding } from "./findings"
import { OutlinePanel } from "./OutlinePanel"
import { OutlineProvider } from "./store"

const OUTLINE = ["# Deck", "", "## One", "", "- [a1] Claim A1", "- [a2] Claim A2", "", "## Two", "", "- [b1] Claim B1", ""].join("\n")
const SLUGS = ["a1", "a2", "b1", "x4", "x5", "x6", "x7", "x8"]
const EIGHT: SpecCheck = {
  ok: true,
  errors: [],
  warnings: SLUGS.map((slug, i) => `specs/outline.md line ${i + 5}: slide ${slug} missing visual`),
  slugs: SLUGS,
}
const PASSED: SpecCheck = { ok: true, errors: [], warnings: [], slugs: [] }
const FAILED: SpecCheck = { ok: false, errors: ["specs/outline.md line 5: slide a1 has no claim"], warnings: [], slugs: ["a1"] }

const row = (slug: string) => document.querySelector<HTMLElement>(`[data-surface='outline-row'][data-slug='${slug}']`)!
const proceed = () => screen.getByRole("button", { name: /Outline looks good/ }) as HTMLButtonElement
const refused = () => proceed().getAttribute("aria-disabled") === "true"
const notice = () => document.querySelector<HTMLElement>("[data-surface-notice]")?.textContent ?? ""
const flush = () => act(async () => { for (let i = 0; i < 10; i++) await Promise.resolve() })

function mount(check: SpecCheck | null, ports: Partial<DeckPorts> = {}, agentBusy = false) {
  const tellChat = ports.tellChat
  return renderWithIntl(
    <NoticeProvider>
      <OutlineProvider deckId="d1" outline={OUTLINE} ports={{ saveOutline: async () => ({ replaced: false }), tellChat, ...ports }} agentBusy={agentBusy}>
        <OutlinePanel check={check} tellChat={tellChat} />
      </OutlineProvider>
    </NoticeProvider>,
  )
}

describe("findings", () => {
  it("a finding is split into its line, its slide and what it says", () => {
    expect(splitFinding("specs/outline.md line 12: slide intro missing body, visual")).toEqual({
      line: 12, slug: "intro", kind: "missing body, visual", text: "specs/outline.md line 12: slide intro missing body, visual",
    })
    expect(splitFinding("the deck has no title")).toMatchObject({ line: null, slug: null, kind: "the deck has no title" })
  })

  it("eight warnings of the same sentence are one group with eight slides", () => {
    const groups = groupFindings(EIGHT)
    expect(groups).toHaveLength(1)
    expect(groups[0]).toMatchObject({ kind: "missing visual", level: "warning" })
    expect(groups[0].items.map((one) => one.slug)).toEqual(SLUGS)
  })
})

describe("the outline with a check", () => {
  it("the badge counts, opens one line per kind with a chip per slide, and a chip selects its row", () => {
    mount(EIGHT, { tellChat: vi.fn() })
    const badge = screen.getByRole("button", { name: /8 warnings/ })
    expect(badge.getAttribute("aria-expanded")).toBe("false")
    fireEvent.click(badge)
    const list = document.getElementById(badge.getAttribute("aria-controls")!)!
    expect(within(list).getAllByRole("listitem")).toHaveLength(1)
    expect(within(list).getAllByRole("button").map((b) => b.textContent)).toEqual(SLUGS)
    fireEvent.click(within(list).getByRole("button", { name: "b1" }))
    expect(row("b1").querySelector("[data-row-button]")!.getAttribute("aria-current")).toBe("true")
  })

  it("errors open the list; a named row is marked and the detail says what was found", () => {
    mount(FAILED, { tellChat: vi.fn() })
    expect(screen.getByRole("button", { name: /1 error/ }).getAttribute("aria-expanded")).toBe("true")
    expect(within(row("a1")).getByTitle("check_specs says something about this slide")).toBeTruthy()
    expect(row("a2").querySelector("[data-surface-check-mark]")).toBeNull()
    fireEvent.click(row("a1").querySelector("[data-row-button]")!)
    const detail = document.querySelector<HTMLElement>("[data-surface='outline-detail'][data-place='side']")!
    expect(within(detail).getByRole("list", { name: "What check_specs says" }).textContent).toContain("has no claim")
  })

  it("Outline looks good waits for the check, for unsent edits and for the agent", async () => {
    const view = mount(FAILED, { tellChat: vi.fn() })
    expect(refused()).toBe(true)
    view.unmount()
    const again = mount(PASSED, { tellChat: vi.fn() }, true)
    expect(refused()).toBe(true)
    again.unmount()
    mount(PASSED, { tellChat: vi.fn() })
    expect(refused()).toBe(false)
    expect(proceed().getAttribute("aria-describedby")).toBeNull()
    fireEvent.doubleClick(row("a1").querySelector("[data-row-button]")!)
    const field = row("a1").querySelector<HTMLTextAreaElement>("textarea[name='outline-claim']")!
    fireEvent.change(field, { target: { value: "Edited" } })
    fireEvent.keyDown(field, { key: "Enter" })
    expect(refused()).toBe(true)
  })

  it("Outline looks good, while it cannot act, takes the focus, is described by why, and sends nothing", async () => {
    const tellChat = vi.fn(async () => "sent" as const)
    mount(FAILED, { tellChat })
    const button = proceed()
    expect(button.disabled).toBe(false)
    button.focus()
    expect(document.activeElement).toBe(button)
    const why = document.getElementById(button.getAttribute("aria-describedby")!)!
    expect(why.textContent).toBe(button.getAttribute("title"))
    expect(why.textContent).not.toBe("")
    fireEvent.click(button)
    await flush()
    expect(tellChat).not.toHaveBeenCalled()
    expect(notice()).toBe("")
  })

  it("an error about a slide is drawn as an error in its row and in its detail", () => {
    mount({ ...FAILED, warnings: ["specs/outline.md line 6: slide a1 missing visual", "specs/outline.md line 7: slide a2 missing visual"] }, { tellChat: vi.fn() })
    const mark = row("a1").querySelector<HTMLElement>("[data-surface-check-mark]")!
    expect(mark.dataset.surfaceCheckMark).toBe("error")
    expect(mark.className).toContain("text-danger-text")
    expect(row("a2").querySelector<HTMLElement>("[data-surface-check-mark]")!.className).toContain("text-warning-text")
    const description = (slug: string) => row(slug).querySelector("[data-row-button]")!.getAttribute("aria-describedby")!
      .split(" ").map((id) => document.getElementById(id)!.textContent).join(" ")
    expect(description("a1")).toMatch(/^Error: /)
    expect(description("a2")).toMatch(/^Warning: /)
    fireEvent.click(row("a1").querySelector("[data-row-button]")!)
    const detail = document.querySelector<HTMLElement>("[data-surface='outline-detail'][data-place='side']")!
    const items = within(detail).getByRole("list", { name: "What check_specs says" }).querySelectorAll("li")
    expect([...items].map((li) => [li.textContent, li.className.includes("text-danger-text") ? "danger" : li.className.includes("text-warning-text") ? "warning" : "?"]))
      .toEqual([["has no claim", "danger"], ["missing visual", "warning"]])
    // One icon per level across the panel: a triangle for warnings, a cross for errors.
    const icon = (el: Element) => el.querySelector("svg")!.getAttribute("class")!.match(/lucide-(triangle-alert|circle-x|circle-alert)/)![1]
    expect([icon(mark), icon(row("a2").querySelector("[data-surface-check-mark]")!), ...[...items].map(icon)])
      .toEqual(["circle-x", "triangle-alert", "circle-x", "triangle-alert"])
  })

  it("Outline looks good tells the chat exactly that, and says it was passed", async () => {
    const tellChat = vi.fn(async () => "handed" as const)
    mount(PASSED, { tellChat })
    fireEvent.click(proceed())
    await flush()
    expect(tellChat).toHaveBeenCalledWith({ text: "The outline in specs/outline.md looks good to me as it is. Continue with the next step." })
    expect(notice()).toContain("Passed to the chat")
  })

  it("a refusal is an error notice with the reason", async () => {
    mount(PASSED, { tellChat: vi.fn(async () => { throw new Error("host said no") }) })
    fireEvent.click(proceed())
    await flush()
    expect(notice()).toContain("Couldn’t pass it to the chat: host said no")
  })

  it("no check (the Web UI): no badge and no Outline looks good", () => {
    mount(null, { tellChat: vi.fn() })
    expect(screen.queryByRole("button", { name: /Outline looks good/ })).toBeNull()
    expect(document.querySelector("[data-surface-check]")).toBeNull()
  })
})
