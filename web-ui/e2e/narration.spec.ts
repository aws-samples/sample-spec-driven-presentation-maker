// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * E2E: an HTML deck built with `"narration": true`, played in the Web UI's sandboxed player.
 *
 * The deck is real reveal.js with the engine's narration player and a hash-only CSP
 * (e2e/fixtures/reveal-deck.ts). Headless Chromium has no voice, so every frame gets a
 * stand-in `speechSynthesis` that records what is spoken and ends an utterance when the test
 * says so. What the engine's own browser test cannot see is checked here: the bar and the
 * captions inside the player's sandbox (an opaque origin), the keys, and no CSP report.
 *
 * `SDPM_NARRATION_SHOTS` (a directory) also saves screenshots for a person to look at.
 */
import { test, expect, type Frame, type Page } from "@playwright/test"
import path from "path"
import { revealDeckHtml, writeHtmlDeck } from "./fixtures/reveal-deck"

const DECK_ID = "e2e-narration"
const TITLE = "HTML deck: E2E Narration Deck"
const CAPTIONS = ["最初の文です。", "次の文です。", "入出力の話。"]
const SPOKEN = ["最初の文です。", "次の文です。", "にゅうしゅつりょくの話。"]

const FAKE_SPEECH = () => {
  const log: { text: string; voice?: string; rate: number }[] = []
  let current: { onstart?: () => void; onend?: () => void; onerror?: (e: unknown) => void } | null = null
  const voices = [
    { name: "Online JA", lang: "ja-JP", localService: false, default: true, voiceURI: "Online JA" },
    { name: "Local JA", lang: "ja-JP", localService: true, default: false, voiceURI: "Local JA" },
  ]
  const w = window as unknown as Record<string, unknown>
  w.SpeechSynthesisUtterance = function (this: Record<string, unknown>, text: string) { this.text = text }
  w.__speech = {
    log,
    finish() { const u = current; current = null; u?.onend?.() },
  }
  const synth = {
    speaking: false, pending: false, paused: false,
    getVoices: () => voices.slice(),
    speak(u: { text: string; voice?: { name: string }; rate: number; onstart?: () => void }) {
      log.push({ text: u.text, voice: u.voice?.name, rate: u.rate })
      current = u
      setTimeout(() => { if (current === u) u.onstart?.() }, 20)
    },
    cancel() { const u = current; current = null; if (u?.onerror) setTimeout(() => u.onerror?.({ error: "interrupted" }), 0) },
    pause() {}, resume() {}, addEventListener() {}, removeEventListener() {},
  }
  Object.defineProperty(window, "speechSynthesis", { configurable: true, get: () => synth })
}

test.beforeAll(() => {
  writeHtmlDeck(DECK_ID, "E2E Narration Deck", revealDeckHtml([
    { title: "One", notes: "最初の文です。次の文です。" },
    { title: "Two", notes: "<ruby>入出力<rt>にゅうしゅつりょく</rt></ruby>の話。\n---\n出典" },
  ], {
    lang: "ja",
    phrases: [
      [{ caption: CAPTIONS[0], speech: SPOKEN[0] }, { caption: CAPTIONS[1], speech: SPOKEN[1] }],
      [{ caption: CAPTIONS[2], speech: SPOKEN[2] }],
    ],
  }))
})

async function shot(page: Page, name: string) {
  if (process.env.SDPM_NARRATION_SHOTS) {
    await page.screenshot({ path: path.join(process.env.SDPM_NARRATION_SHOTS, `webui-${name}.png`) }) // nosemgrep: path-join-resolve-traversal — a constant file name under the screenshot directory the test runner sets
  }
}

async function deckFrame(page: Page): Promise<Frame> {
  const handle = await page.locator(`iframe[title="${TITLE}"]`).elementHandle()
  const frame = await handle!.contentFrame()
  return frame!
}

test("the narration bar plays in the sandboxed player: captions, slides, keys, no CSP report", async ({ page }) => {
  const problems: string[] = []
  page.on("console", (m) => { if (m.type() === "error" || /Content.Security.Policy/i.test(m.text())) problems.push(m.text()) })
  page.on("pageerror", (e) => problems.push(String(e)))
  await page.addInitScript(FAKE_SPEECH)

  await page.goto(`/decks#${DECK_ID}`)
  await page.getByRole("tab", { name: /Slides/ }).click()
  const player = page.frameLocator(`iframe[title="${TITLE}"]`)
  await expect(player.locator("section.present h1")).toHaveText("One", { timeout: 30_000 })
  await expect(page.locator(`iframe[title="${TITLE}"]`))
    .toHaveAttribute("sandbox", "allow-scripts allow-popups allow-popups-to-escape-sandbox")

  // The bar is there, stopped, with the deck's on-device voice picked.
  const bar = player.getByRole("group", { name: "読み上げ" })
  await expect(bar).toBeVisible()
  await expect(bar.getByRole("button", { name: "再生" })).toBeVisible()
  await expect(player.locator(".sdpm-nr-status")).toHaveText("停止中")
  await shot(page, "01-bar")

  // Space on the focused play button plays; the slide does not move.
  await bar.getByRole("button", { name: "再生" }).focus()
  await page.keyboard.press("Space")
  const frame = await deckFrame(page)
  const spoken = () => frame.evaluate(() => (window as unknown as { __speech: { log: { text: string; voice?: string }[] } }).__speech.log)
  await expect.poll(async () => (await spoken()).map((e) => e.text)).toEqual(SPOKEN.slice(0, 1))
  expect((await spoken())[0].voice).toBe("Local JA")
  await expect(player.locator(".sdpm-nr-cap")).toHaveText(CAPTIONS[0])
  await expect(player.locator("section.present h1")).toHaveText("One")
  await shot(page, "02-caption")

  // The reading goes on and turns the slide.
  await frame.evaluate(() => (window as unknown as { __speech: { finish(): void } }).__speech.finish())
  await expect(player.locator(".sdpm-nr-cap")).toHaveText(CAPTIONS[1])
  await frame.evaluate(() => (window as unknown as { __speech: { finish(): void } }).__speech.finish())
  await expect(player.locator("section.present h1")).toHaveText("Two")
  await expect(player.locator(".sdpm-nr-cap")).toHaveText(CAPTIONS[2])
  await expect.poll(async () => (await spoken()).map((e) => e.text)).toEqual(SPOKEN)
  await shot(page, "03-next-slide")

  // Pause, then the arrow keys move the deck again once the bar lets go of the focus.
  await bar.getByRole("button", { name: "一時停止" }).click()
  await expect(player.locator(".sdpm-nr-status")).toHaveText("一時停止中")
  await page.keyboard.press("ArrowLeft")
  await expect(player.locator("section.present h1")).toHaveText("One")
  await expect(player.locator(".sdpm-nr-progress")).toHaveText("1/2 枚目・1/2 句")
  expect((await spoken()).length).toBe(3)

  // The menu opens inside the frame.
  await player.getByRole("button", { name: "読み上げの設定" }).click()
  await expect(player.getByRole("button", { name: "左下に小さく" })).toBeVisible()
  await shot(page, "04-menu")
  await page.keyboard.press("Escape")
  await expect(player.getByRole("button", { name: "左下に小さく" })).toBeHidden()

  // UI review P10: after a click on the bar the keys go to the deck's frame, and S still opens the
  // Web UI's speaker view (the deck sends it up). P11: this page has no full screen of its own,
  // so the bar keeps its button.
  await expect(player.locator(".sdpm-nr-fs")).toBeVisible()
  await bar.getByRole("button", { name: "停止", exact: true }).click()
  const popup = page.waitForEvent("popup")
  await page.keyboard.press("s")
  await (await popup).close()

  expect(problems).toEqual([])
})

test("Present shows the bar too", async ({ page }) => {
  await page.addInitScript(FAKE_SPEECH)
  await page.goto(`/present/#${DECK_ID}`)
  const deck = page.frameLocator(`iframe[title="${TITLE}"]`)
  await expect(deck.locator("section.present h1")).toHaveText("One", { timeout: 30_000 })
  await expect(deck.getByRole("group", { name: "読み上げ" })).toBeVisible()
  // UI review P11: Present has its own full screen button, so the bar's is not shown.
  await expect(deck.locator(".sdpm-nr-fs")).toBeHidden()
  await expect(page.getByRole("button", { name: /Full screen/ })).toBeVisible()
  await shot(page, "05-present")
})
