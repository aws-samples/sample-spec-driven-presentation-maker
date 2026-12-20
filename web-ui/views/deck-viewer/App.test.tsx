// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0

import { afterEach, beforeEach, describe, expect, it } from "vitest"
import { act, render, screen } from "@testing-library/react"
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
    expect(screen.getByRole("alert").textContent).toBe("The host did not start this view: refused")
    act(() => host.setLanguage("ja"))
    expect(screen.getByRole("alert").textContent).toBe("ホストがこのビューを開始できませんでした: refused")
  })

  it("says a reading of another shape in the view's words, with a retry", async () => {
    bridge.answers.deck = { deck_id: "decks/q3" }
    await act(async () => {
      bridge.toolResult({ structuredContent: { deck_id: "decks/q3" } })
      await bridge.resolveReady()
    })
    expect(screen.getByRole("alert").textContent).toBe("Could not load the deck: The server's answer was not in the shape this view reads.")
    bridge.answers.deck = deckPayload()
    await act(async () => {
      screen.getByRole("button", { name: "Try again" }).click()
      await settle()
    })
    expect(screen.getByRole("heading").textContent).toBe("Q3 review")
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
