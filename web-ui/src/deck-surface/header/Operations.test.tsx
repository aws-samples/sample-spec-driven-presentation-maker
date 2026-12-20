// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0

import { describe, expect, it, vi } from "vitest"
import { fireEvent, screen, waitFor } from "@testing-library/react"
import { renderWithIntl } from "@/test/renderWithIntl"
import { PORT_SETS } from "@/deck-surface/testing/memoryPorts"
import type { DeckOperations } from "@/deck-surface/ports"
import { NoticeProvider } from "@/deck-surface/ui/Notice"
import { Operations } from "./Operations"

const mount = (operations: DeckOperations | undefined, format: "pptx" | "html" = "pptx", locale: "en" | "ja" = "en") =>
  renderWithIntl(<NoticeProvider><Operations operations={operations} format={format} /></NoticeProvider>, { locale })

describe.each(PORT_SETS)("Operations ($name ports)", ({ make }) => {
  it("draws a button for each operation passed, an icon and a word, named in full", async () => {
    const m = make()
    mount(m.ports.operations)
    fireEvent.click(screen.getByRole("button", { name: "Open folder" }))
    fireEvent.click(screen.getByRole("button", { name: "Open PPTX" }))
    await waitFor(() => expect(m.calls.map((c) => c.port)).toEqual(["openFolder", "openFile"]))
    expect(screen.getByText("Folder")).toBeTruthy()
    const shown = m.name === "webui"
    expect(!!screen.queryByRole("button", { name: "Present in a new tab" })).toBe(shown)
    expect(!!screen.queryByRole("button", { name: "Download PPTX" })).toBe(shown)
  })
})

describe("Operations", () => {
  it("nothing without operations", () => {
    const { container } = mount(undefined)
    expect(container.textContent).toBe("")
  })

  it("two downloads are a menu; one is a button", () => {
    const run = vi.fn(async () => {})
    mount({ downloads: [{ id: "pptx", enabled: false, run }, { id: "pptx-without-notes", enabled: true, run }] })
    expect(screen.getByRole("button", { name: "Download PPTX" }).getAttribute("aria-haspopup")).toBe("menu")
    expect(screen.getByRole("menuitem", { name: "With speaker notes", hidden: true }).getAttribute("aria-disabled")).toBe("true")
  })

  it("an HTML deck's file and download say HTML", () => {
    const run = vi.fn(async () => {})
    mount({ openFile: { enabled: true, run }, downloads: [{ id: "html", enabled: true, run }] }, "html")
    expect(screen.getByRole("button", { name: "Open HTML" })).toBeTruthy()
    expect(screen.getByRole("button", { name: "Download HTML" }).getAttribute("aria-haspopup")).toBeNull()
  })

  it("a failure is the surface's notice with Retry, which runs it again, and nothing in the console", async () => {
    const run = vi.fn().mockRejectedValueOnce(new Error("busy")).mockResolvedValue(undefined)
    const consoleError = vi.spyOn(console, "error").mockImplementation(() => {})
    mount({ openFolder: { enabled: true, run } }, "pptx", "ja")
    fireEvent.click(screen.getByRole("button", { name: "フォルダを開く" }))
    await waitFor(() => expect(document.querySelector("[data-surface='notice']")?.textContent).toContain("フォルダを開けませんでした"))
    fireEvent.click(screen.getByRole("button", { name: "再試行" }))
    await waitFor(() => expect(run).toHaveBeenCalledTimes(2))
    expect(consoleError).not.toHaveBeenCalled()
  })
})
