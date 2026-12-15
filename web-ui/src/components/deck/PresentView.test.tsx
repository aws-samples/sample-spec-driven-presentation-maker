// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * The Present page plays the deck in the in-app player's sandbox, filling the window, gives
 * it the keys on load, and keeps the deck's presigned URL out of the address bar.
 */

import fs from "fs"
import path from "path"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { act, fireEvent, screen } from "@testing-library/react"
import { renderWithIntl } from "@/test/renderWithIntl"
import { presentDeckId, presentPath } from "@/lib/present"

const { getDeck } = vi.hoisted(() => ({ getDeck: vi.fn() }))
vi.mock("@/services/deckService", async (orig) => ({
  ...(await orig<typeof import("@/services/deckService")>()),
  getDeck,
}))

import { PRESENT_REFRESH_MS, PresentView } from "./PresentView"

const URL_1 = "https://bucket.s3.ap-northeast-1.amazonaws.com/html/d1/abc.html?X-Amz-Signature=1"
const URL_2 = URL_1.replace("Signature=1", "Signature=2")
const HTML_DECK = { deckId: "d1", name: "Launch", outputFormat: "html", htmlUrl: URL_1, slideSize: { width: 1920, height: 1080 } }

async function present(hash = "#d1") {
  window.history.replaceState(null, "", `/decks/present/${hash}`)
  renderWithIntl(<PresentView idToken="tok" />)
  await act(async () => {})
}

describe("PresentView", () => {
  beforeEach(() => { getDeck.mockResolvedValue(HTML_DECK) })
  afterEach(() => { vi.useRealTimers(); getDeck.mockReset(); window.history.replaceState(null, "", "/") })

  it("plays the deck in the player's sandbox, with full screen, and no URL in the address", async () => {
    await present()
    expect(getDeck).toHaveBeenCalledWith("d1", "tok")
    const frame = screen.getByTitle("HTML deck: Launch") as HTMLIFrameElement
    expect(frame.getAttribute("src")).toBe(URL_1)
    expect(frame.getAttribute("sandbox")).toBe("allow-scripts allow-popups allow-popups-to-escape-sandbox")
    expect(frame.getAttribute("allow")).toBe("fullscreen *")
    expect(frame.getAttribute("referrerpolicy")).toBe("no-referrer")
    expect(window.location.href).not.toContain("X-Amz")
    expect(window.location.pathname + window.location.hash).toBe("/decks/present/#d1")
    expect(screen.getByRole("button", { name: "Speaker view" })).toBeTruthy()
    expect(screen.getByRole("button", { name: "Full screen" })).toBeTruthy()
    expect(document.title).toBe("Launch")
  })

  it("gives the deck the keys when it loads", async () => {
    await present()
    const frame = screen.getByTitle("HTML deck: Launch")
    expect(document.activeElement).not.toBe(frame)
    fireEvent.load(frame)
    expect(document.activeElement).toBe(frame)
  })

  it("full screen is the deck's frame", async () => {
    await present()
    const frame = screen.getByTitle("HTML deck: Launch") as HTMLIFrameElement
    const full = vi.fn().mockResolvedValue(undefined)
    frame.requestFullscreen = full
    fireEvent.click(screen.getByRole("button", { name: "Full screen" }))
    expect(full).toHaveBeenCalled()
  })

  it("fetches a fresh URL before it runs out, without reloading the deck", async () => {
    vi.useFakeTimers()
    await present()
    getDeck.mockResolvedValue({ ...HTML_DECK, htmlUrl: URL_2 })
    await act(async () => { await vi.advanceTimersByTimeAsync(PRESENT_REFRESH_MS) })
    expect(getDeck).toHaveBeenCalledTimes(2)
    expect(PRESENT_REFRESH_MS).toBeLessThan(15 * 60 * 1000)
    expect(screen.getByTitle("HTML deck: Launch").getAttribute("src")).toBe(URL_1)
  })

  it.each([
    ["no deck id", "", "No deck to present. Open Present from a deck's page."],
    ["a bad deck id", "#..%2Fx", "No deck to present. Open Present from a deck's page."],
  ])("says so for %s, and asks for nothing", async (_name, hash, text) => {
    await present(hash)
    expect(screen.getByRole("status").textContent).toBe(text)
    expect(getDeck).not.toHaveBeenCalled()
  })

  it("says so for a PPTX deck or one it cannot read", async () => {
    getDeck.mockResolvedValue({ ...HTML_DECK, outputFormat: undefined, htmlUrl: undefined })
    await present()
    expect(screen.getByRole("status").textContent).toBe("This deck is not an HTML deck, or it is not built yet.")
  })

  it("says so when the deck cannot be loaded", async () => {
    vi.spyOn(console, "error").mockImplementation(() => {})
    getDeck.mockRejectedValue(new Error("Failed to get deck: 403"))
    await present()
    expect(screen.getByRole("status").textContent).toBe("Couldn't load the deck. You may not have access to it.")
  })
})

describe("Present route", () => {
  it("is in the (authenticated) layout, whose sign-in covers every page in it", () => {
    const app = path.resolve(__dirname, "..", "..", "app")
    expect(fs.existsSync(path.join(app, "(authenticated)", "decks", "present", "page.tsx"))).toBe(true)
    expect(fs.readFileSync(path.join(app, "(authenticated)", "layout.tsx"), "utf-8")).toContain("<AuthProvider>")
  })
})

describe("present address", () => {
  it("round-trips a deck id and refuses anything else", () => {
    expect(presentPath("d-1_x")).toBe("/decks/present/#d-1_x")
    expect(presentDeckId("#d-1_x")).toBe("d-1_x")
    for (const hash of ["", "#", "#../x", "#a/b", "#.hidden", "#%E0%A4%A", "#a b", `#${"x".repeat(129)}`]) {
      expect(presentDeckId(hash), hash).toBeNull()
    }
  })
})
