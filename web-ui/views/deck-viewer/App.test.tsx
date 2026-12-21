// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0

import { afterEach, beforeEach, describe, expect, it } from "vitest"
import { act, render, screen, within } from "@testing-library/react"
import { NextIntlClientProvider } from "next-intl"
import { useSyncExternalStore } from "react"
import { App } from "./App"
import { createHost, type Host } from "./host"
import { MESSAGES } from "./messages"
import { deckPayload } from "./testing/fixtures"
import { installFakeBridge, type FakeBridge } from "./testing/fakeBridge"

const STILL = { now: () => 0, setTimeout: () => 0, clearTimeout: () => {} }
const settle = () => new Promise<void>((resolve) => setTimeout(resolve, 0))

/** App under the provider main.tsx puts it in: the words follow the host's language. */
function Root({ host }: { host: Host }) {
  const { locale } = useSyncExternalStore(host.subscribe, host.getSnapshot)
  return (
    <NextIntlClientProvider locale={locale} messages={MESSAGES[locale]} timeZone="UTC">
      <App host={host} />
    </NextIntlClientProvider>
  )
}

let bridge: FakeBridge
let host: Host

beforeEach(() => {
  document.body.innerHTML = `<div id="root"></div>`
  bridge = installFakeBridge()
  host = createHost({ clock: STILL })!
  render(<Root host={host} />, { container: document.getElementById("root")! })
})

afterEach(() => {
  delete window.sdpmBridge
})

describe("the deck viewer", () => {
  it("says a failure again in the language the reader chooses", async () => {
    await act(async () => {
      bridge.toolResult({ structuredContent: { deck_id: "decks/q3" } })
      await bridge.rejectReady(new Error("refused"))
    })
    expect(screen.getByText("The host did not start this view: refused")).toBeTruthy()
    act(() => host.setLanguage("ja"))
    expect(screen.getByText("ホストがこのビューを開始できませんでした: refused")).toBeTruthy()
  })

  it("says a reading of another shape in the view's words, with a retry", async () => {
    bridge.answers.deck = { deck_id: "decks/q3" }
    await act(async () => {
      bridge.toolResult({ structuredContent: { deck_id: "decks/q3" } })
      await bridge.resolveReady()
    })
    expect(screen.getByText("Could not load the deck: The server's answer was not in the shape this view reads.")).toBeTruthy()
    bridge.answers.deck = deckPayload()
    await act(async () => {
      screen.getByRole("button", { name: "Reload" }).click()
      await settle()
    })
    expect(document.querySelector('[data-surface="root"]')!.getAttribute("data-state")).toBe("ready")
    expect(screen.getAllByText("Q3 review").length).toBeGreaterThan(0)
    // The surface's four tabs, the one the tool asked for first (none here: the outline).
    expect([...document.querySelectorAll<HTMLElement>('[data-surface="tab"]')].map((t) => t.dataset.tab)).toEqual(["brief", "artDirection", "outline", "slides"])
  })

  it("a reading that fails while the deck is shown is said under it, with Reload", async () => {
    bridge.answers.deck = deckPayload()
    await act(async () => {
      bridge.toolResult({ structuredContent: { deck_id: "decks/q3" } })
      await bridge.resolveReady()
      await settle()
    })
    expect(document.querySelector('[data-surface="root"]')!.getAttribute("data-state")).toBe("ready")
    bridge.answers.deck = new Error("down")
    await act(async () => {
      host.reload()
      await settle()
    })
    const notice = document.querySelector<HTMLElement>('[data-surface="notice"][data-surface-notice="error"]')!
    expect(notice.textContent).toContain("The deck could not be read again. It will be tried again.")
    expect(document.querySelector('[data-surface="root"]')!.getAttribute("data-state")).toBe("ready")
    bridge.answers.deck = deckPayload()
    await act(async () => {
      within(notice).getByRole("button", { name: "Reload" }).click()
      await settle()
    })
    expect(document.querySelector('[data-surface="notice"][data-surface-notice="error"]')).toBeNull()
  })

  it("has the reading contract's status line under the surface, a live region with nothing to say yet", () => {
    const status = document.querySelector<HTMLElement>('[data-chrome="status"]')!
    expect(status.getAttribute("role")).toBe("status")
    expect(status.textContent).toBe("")
    expect(status.parentElement!.id).toBe("root")
    expect(status.previousElementSibling!.getAttribute("data-surface")).toBe("root")
  })

  it("is placed inline as the host lays it out, and fills the frame in full screen", async () => {
    const root = () => document.querySelector<HTMLElement>('[data-surface="root"]')!
    expect(root().dataset).toMatchObject({ placement: "content", layout: "compact", state: "loading" })
    act(() => bridge.layoutChange?.("wide"))
    expect(root().dataset.layout).toBe("wide")
    const say = bridge.fullScreen.mock.calls[0][2] as (full: boolean) => void
    act(() => say(true))
    expect(root().dataset.placement).toBe("fill")
  })
})
