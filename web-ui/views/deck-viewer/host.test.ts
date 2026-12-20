// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0

import { afterEach, beforeEach, describe, expect, it } from "vitest"
import type { Clock } from "./follow"
import { createHost, type Host } from "./host"
import { BadAnswer, HostRefused } from "./ports"
import { deckPayload } from "./testing/fixtures"
import { installFakeBridge, type FakeBridge } from "./testing/fakeBridge"

/** Following is not what these tests look at: its timers never fire (follow.test.ts has them). */
const STILL: Clock = { now: () => 0, setTimeout: () => 0, clearTimeout: () => {} }
const settle = () => new Promise<void>((resolve) => setTimeout(resolve, 0))

let bridge: FakeBridge
let host: Host

function start(): Host {
  const made = createHost({ clock: STILL })
  if (!made) throw new Error("no host")
  host = made
  return made
}

const read = () => host.getSnapshot().read
const failure = () => {
  const now = read()
  return now.status === "failed" ? now.failure : null
}

beforeEach(() => {
  document.body.innerHTML = `<div id="root"></div>`
  document.documentElement.lang = "en"
  bridge = installFakeBridge()
  bridge.answers.deck = deckPayload()
})

afterEach(() => {
  delete window.sdpmBridge
})

describe("making the host", () => {
  it("needs the bridge and #root", () => {
    delete window.sdpmBridge
    expect(createHost({ clock: STILL })).toBeNull()
    installFakeBridge()
    document.body.innerHTML = ""
    expect(createHost({ clock: STILL })).toBeNull()
  })

  it("starts loading, with no first tab and nothing to reload", () => {
    start()
    expect(read()).toEqual({ status: "loading" })
    expect(host.getSnapshot().initialTab).toBeUndefined()
    expect(host.getSnapshot().canReload).toBe(false)
    expect(bridge.calls).toEqual([])
  })
})

describe("the first reading", () => {
  it("starts once the host has answered, the result has arrived and a deck is known, and not before", async () => {
    start()
    bridge.toolInput({ arguments: { deck_id: "decks/q3" } })
    await bridge.resolveReady()
    expect(bridge.calls).toEqual([])
    expect(read().status).toBe("loading")
    bridge.toolResult({ structuredContent: { deck_id: "decks/q3", tab: "slides" } })
    await settle()
    expect(bridge.calls).toEqual([{ action: "deck", args: { deck_id: "decks/q3" } }])
    const now = read()
    expect(now.status).toBe("ready")
    expect(now.status === "ready" && now.deck.snapshot.title).toBe("Q3 review")
    expect(host.getSnapshot().canReload).toBe(true)
  })

  it("waits for the host's answer when the result came first, and gives the first tab before the first ready", async () => {
    start()
    bridge.toolResult({ structuredContent: { deck_id: "decks/q3", tab: "brief" } })
    expect(host.getSnapshot().initialTab).toBe("brief")
    expect(read().status).toBe("loading")
    await settle()
    expect(bridge.calls).toEqual([])
    await bridge.resolveReady()
    expect(read().status).toBe("ready")
  })

  it.each([
    ["the Remote server's string", { structuredContent: { result: JSON.stringify({ deck_id: "decks/r", tab: "slides" }) } }],
    ["structuredContent", { structuredContent: { deck_id: "decks/r", tab: "slides" } }],
    ["the text", { content: [{ type: "text", text: JSON.stringify({ deck_id: "decks/r", tab: "slides" }) }] }],
  ])("reads the result's deck and tab from %s", async (_form, result) => {
    start()
    bridge.toolResult(result)
    await bridge.resolveReady()
    expect(host.getSnapshot().deckId).toBe("decks/r")
    expect(host.getSnapshot().initialTab).toBe("slides")
    expect(bridge.calls[0]).toEqual({ action: "deck", args: { deck_id: "decks/r" } })
  })

  it("takes the deck from the tool's input when the result has none, and the result's over the input's", async () => {
    start()
    bridge.toolInput({ arguments: { deck_id: "decks/input" } })
    bridge.toolResult({ structuredContent: { ok: true } })
    expect(host.getSnapshot().deckId).toBe("decks/input")
    expect(host.getSnapshot().initialTab).toBe("outline")
    await bridge.resolveReady()
    expect(bridge.calls[0].args).toEqual({ deck_id: "decks/input" })

    document.body.innerHTML = `<div id="root"></div>`
    bridge = installFakeBridge()
    bridge.answers.deck = deckPayload()
    start()
    bridge.toolInput({ arguments: { deck_id: "decks/input" } })
    bridge.toolResult({ structuredContent: { deck_id: "decks/result" } })
    expect(host.getSnapshot().deckId).toBe("decks/result")
  })

  it("a tab of another name is the outline", () => {
    start()
    bridge.toolResult({ structuredContent: { deck_id: "decks/q3", tab: "notes" } })
    expect(host.getSnapshot().initialTab).toBe("outline")
  })
})

describe("what fails before the deck is shown", () => {
  it("the tool's error: its words, the outline, and a retry only with a deck, which reads after all", async () => {
    start()
    bridge.toolResult({ isError: true, content: [{ type: "text", text: "no such deck" }] })
    expect(host.getSnapshot().initialTab).toBe("outline")
    expect(failure()).toMatchObject({ kind: "toolResult", retry: false })
    expect((failure()?.error as Error).message).toBe("no such deck")
    await bridge.resolveReady()
    expect(bridge.calls).toEqual([])
    bridge.toolInput({ arguments: { deck_id: "decks/q3" } })
    expect(failure()).toMatchObject({ kind: "toolResult", retry: true })
    host.reload()
    expect(read().status).toBe("loading")
    await settle()
    expect(bridge.calls).toEqual([{ action: "deck", args: { deck_id: "decks/q3" } }])
    expect(read().status).toBe("ready")
  })

  it("the tool's error without words says error", () => {
    start()
    bridge.toolResult({ isError: true })
    expect((failure()?.error as Error).message).toBe("error")
  })

  it("the host refused ui/initialize: could not start, no retry, no reading", async () => {
    start()
    bridge.toolResult({ structuredContent: { deck_id: "decks/q3" } })
    await bridge.rejectReady(new Error("refused"))
    expect(failure()).toMatchObject({ kind: "couldNotStart", retry: false })
    expect((failure()?.error as Error).message).toBe("refused")
    expect(bridge.calls).toEqual([])
    expect(host.getSnapshot().canReload).toBe(false)
  })

  it("no deck in the result nor the input: said once the host has answered, no retry", async () => {
    start()
    bridge.toolResult({ structuredContent: { ok: true } })
    expect(read().status).toBe("loading")
    await bridge.resolveReady()
    expect(failure()).toMatchObject({ kind: "noDeckPassed", retry: false })
  })

  it("a host that passes no tool calls: said, no retry, no reading", async () => {
    start()
    bridge.toolResult({ structuredContent: { deck_id: "decks/q3" } })
    await bridge.resolveReady({ hostCapabilities: {} })
    expect(failure()).toMatchObject({ kind: "noToolCalls", retry: false })
    host.reload()
    await settle()
    expect(bridge.calls).toEqual([])
  })

  it.each([
    ["the server's refusal", { isError: true, content: [{ type: "text", text: "the deck is not there" }] }, Error, "the deck is not there"],
    ["an answer without structuredContent", { content: [{ type: "text", text: "odd" }] }, Error, "odd"],
    ["an answer of another shape", { structuredContent: { deck_id: "decks/q3" } }, BadAnswer, null],
    ["a request the host refused", new Error("no tools now"), HostRefused, "no tools now"],
  ])("the first reading failed (%s): load failed with a retry that reads again", async (_what, answer, kind, words) => {
    bridge.answers.deck = answer
    start()
    bridge.toolResult({ structuredContent: { deck_id: "decks/q3" } })
    await bridge.resolveReady()
    expect(failure()).toMatchObject({ kind: "loadFailed", retry: true })
    expect(failure()?.error).toBeInstanceOf(kind)
    if (words) expect((failure()?.error as Error).message).toBe(words)
    bridge.answers.deck = deckPayload()
    host.reload()
    expect(read().status).toBe("loading")
    await settle()
    expect(read().status).toBe("ready")
  })

  it("the tool's error with a deck but a refused start: no retry, since a reading would wait for the start", async () => {
    start()
    bridge.toolInput({ arguments: { deck_id: "decks/q3" } })
    bridge.toolResult({ isError: true, content: [{ type: "text", text: "x" }] })
    expect(failure()).toMatchObject({ kind: "toolResult", retry: true })
    await bridge.rejectReady(new Error("refused"))
    expect(failure()).toMatchObject({ kind: "toolResult", retry: false })
  })

  it.each([
    ["the tool's error over a refused start", async () => {
      bridge.toolResult({ isError: true, content: [{ type: "text", text: "x" }] })
      await bridge.rejectReady(new Error("refused"))
    }, "toolResult"],
    ["a refused start over a missing deck", async () => {
      bridge.toolResult({ structuredContent: {} })
      await bridge.rejectReady(new Error("refused"))
    }, "couldNotStart"],
    ["a missing deck over a host without tool calls", async () => {
      bridge.toolResult({ structuredContent: {} })
      await bridge.resolveReady({ hostCapabilities: {} })
    }, "noDeckPassed"],
    ["the tool's error over a host without tool calls", async () => {
      bridge.toolInput({ arguments: { deck_id: "decks/q3" } })
      bridge.toolResult({ isError: true })
      await bridge.resolveReady({ hostCapabilities: {} })
    }, "toolResult"],
  ])("says %s", async (_what, happen, kind) => {
    start()
    await happen()
    expect(failure()?.kind).toBe(kind)
  })
})

describe("readings after the first", () => {
  it("a reading that changes only writable or open keeps the deck shown", async () => {
    start()
    bridge.toolResult({ structuredContent: { deck_id: "decks/q3" } })
    await bridge.resolveReady()
    const first = read()
    bridge.answers.deck = deckPayload({ writable: false, open: null })
    host.reload()
    await settle()
    const now = read()
    expect(now.status).toBe("ready")
    expect(now.status === "ready" && now.deck.writable).toBe(false)
    expect(now.status === "ready" && now.deck.open).toBeNull()
    expect(first.status === "ready" && now.status === "ready" && now.deck.snapshot.slides).toEqual(
      first.status === "ready" ? first.deck.snapshot.slides : null,
    )
  })

  it("call rejects with the result's words, and a refused request as HostRefused", async () => {
    start()
    bridge.answers.styles = { isError: true, content: [{ type: "text", text: "nope" }] }
    await expect(host.call("styles", {})).rejects.toThrow("nope")
    bridge.answers.styles = new Error("busy")
    await expect(host.call("styles", {})).rejects.toBeInstanceOf(HostRefused)
    bridge.answers.styles = { styles: [] }
    await expect(host.call("styles", {})).resolves.toEqual({ styles: [] })
  })
})

describe("the bridge's helpers", () => {
  it("fold and full screen are bound once per node, set to the view's state, and refreshed once the host answers", async () => {
    start()
    const fold = document.createElement("button")
    const full = document.createElement("button")
    const says: boolean[] = []
    host.bindFold(fold, (on) => says.push(on))
    host.bindFold(fold, () => {})
    host.bindFold(null, () => {})
    host.bindFullScreen(full, () => {})
    host.bindFullScreen(full, () => {})
    host.bindFullScreen(null, () => {})
    expect(bridge.foldable).toHaveBeenCalledTimes(1)
    expect(bridge.fullScreen).toHaveBeenCalledTimes(1)
    expect(bridge.foldHandles[0].set).toHaveBeenCalledWith(false)
    expect(bridge.fullHandles[0].refresh).toHaveBeenCalledTimes(1)

    fold.click()
    expect(host.getSnapshot().collapsed).toBe(true)
    expect(says.at(-1)).toBe(true)
    const again = document.createElement("button")
    host.bindFold(again, () => {})
    expect(bridge.foldable).toHaveBeenCalledTimes(2)
    expect(bridge.foldHandles[1].set).toHaveBeenLastCalledWith(true)
    expect(host.getSnapshot().collapsed).toBe(true)

    await bridge.resolveReady()
    expect(bridge.foldHandles[1].refresh).toHaveBeenCalledTimes(1)
    expect(bridge.fullHandles[0].refresh).toHaveBeenCalledTimes(2)
    host.expand()
    expect(host.getSnapshot().collapsed).toBe(false)
  })

  it("the layout is the bridge's, wide or compact", () => {
    bridge.layoutNow = "wide"
    start()
    expect(host.getSnapshot().wide).toBe(true)
    bridge.layoutChange?.("compact")
    expect(host.getSnapshot().wide).toBe(false)
  })

  it("a language chosen is written on <html lang> and refreshes the helpers' words", () => {
    start()
    host.bindFold(document.createElement("button"), () => {})
    host.bindFullScreen(document.createElement("button"), () => {})
    host.setLanguage("ja")
    expect(host.getSnapshot()).toMatchObject({ locale: "ja", languageChoice: "ja" })
    expect(document.documentElement.lang).toBe("ja")
    expect(bridge.foldHandles[0].refresh).toHaveBeenCalledTimes(1)
    expect(bridge.fullHandles[0].refresh).toHaveBeenCalledTimes(2)
    host.setLanguage("default")
    expect(host.getSnapshot()).toMatchObject({ locale: "en", languageChoice: "default" })
    expect(document.documentElement.lang).toBe("en")
  })

  it("the default language follows the host's, once it has answered and when its context changes", async () => {
    start()
    bridge.hostLocale = "ja-JP"
    await bridge.resolveReady()
    expect(host.getSnapshot().locale).toBe("ja")
    bridge.hostLocale = "en-US"
    bridge.hostContextChanged()
    expect(host.getSnapshot().locale).toBe("en")
    expect(document.documentElement.lang).toBe("en")
  })

  it("a theme chosen goes to the bridge", () => {
    start()
    host.setTheme("light")
    expect(host.getSnapshot().themeChoice).toBe("light")
    expect(bridge.theme()).toBe("light")
  })
})
