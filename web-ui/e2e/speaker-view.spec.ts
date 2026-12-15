// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * E2E: the Web UI's speaker view of an HTML deck.
 *
 * The deck is real reveal.js: the vendored reveal.js and notes plugin, and the engine's own
 * `Reveal.initialize` script (e2e/fixtures/reveal-deck.ts), served by /api/preview in the player's sandbox
 * like any local HTML deck. The speaker view opens from the player's button in a window of
 * its own, shows the notes as text, and follows the deck when it is moved from there.
 */
import { test, expect } from "@playwright/test"
import { revealDeckHtml, writeHtmlDeck } from "./fixtures/reveal-deck"

const DECK_ID = "e2e-speaker-view"

test.beforeAll(() => {
  writeHtmlDeck(DECK_ID, "E2E Speaker Deck", revealDeckHtml([
    { title: "One", notes: "<p>First <b>note</b></p><img src=\"x\" onerror=\"document.title='pwned'\">" },
    { title: "Two", notes: "Second note" },
    { title: "Three", notes: "" },
  ]))
})

test("the speaker view opens from the player, shows the notes as text and follows the deck", async ({ page }) => {
  await page.goto(`/decks#${DECK_ID}`)
  await page.getByRole("tab", { name: /Slides/ }).click()
  const player = page.frameLocator('iframe[title="HTML deck: E2E Speaker Deck"]')
  await expect(player.locator("section.present h1")).toHaveText("One", { timeout: 30_000 })

  const [speaker] = await Promise.all([
    page.waitForEvent("popup"),
    page.getByRole("button", { name: "Speaker view" }).click(),
  ])
  const notes = speaker.getByTestId("speaker-notes")
  await expect(speaker.getByTestId("speaker-slide")).toHaveText("Slide 1", { timeout: 15_000 })
  await expect(notes).toHaveText("First note")
  await expect(notes.locator("b, img")).toHaveCount(0)
  await expect(speaker).toHaveTitle("Speaker view: E2E Speaker Deck")

  // The current and next slide frames show slides one and two.
  const current = speaker.frameLocator('iframe[title="Current slide"]')
  const upcoming = speaker.frameLocator('iframe[title="Next slide"]')
  await expect(current.locator("section.present h1")).toHaveText("One")
  await expect(upcoming.locator("section.present h1")).toHaveText("Two")

  // Moved from the speaker view: the player, the slide frames and the notes follow.
  await speaker.keyboard.press("ArrowRight")
  await expect(player.locator("section.present h1")).toHaveText("Two")
  await expect(speaker.getByTestId("speaker-slide")).toHaveText("Slide 2")
  await expect(notes).toHaveText("Second note")
  await expect(current.locator("section.present h1")).toHaveText("Two")
  await expect(upcoming.locator("section.present h1")).toHaveText("Three")

  // Moved in the player: the speaker view follows.
  await page.bringToFront()
  await player.locator("section.present h1").click()
  await page.keyboard.press("ArrowRight")
  await expect(player.locator("section.present h1")).toHaveText("Three")
  await expect(speaker.getByTestId("speaker-slide")).toHaveText("Slide 3")
  await expect(notes).toHaveText("No notes on this slide.")

  // The timer runs.
  await expect(speaker.getByTestId("speaker-timer")).toHaveText(/^0:0[1-9]$/, { timeout: 5_000 })

  // S with the keys in the deck: reveal.js's own speaker view (which cannot load from the
  // sandbox) does not open.
  const opened: unknown[] = []
  page.context().on("page", (p) => opened.push(p))
  await page.keyboard.press("s")
  await page.waitForTimeout(1_000)
  expect(opened).toHaveLength(0)
  await expect(speaker).not.toHaveTitle("pwned")
})
