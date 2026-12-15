// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * E2E: the Web UI's speaker view of an HTML deck.
 *
 * The deck is real reveal.js: the vendored reveal.js and notes plugin, and the engine's own
 * `Reveal.initialize` script (e2e/fixtures/reveal-config.js, kept equal to the engine's by
 * tests/test_web_ui_e2e_reveal_fixture.py), served by /api/preview in the player's sandbox
 * like any local HTML deck. The speaker view opens from the player's button in a window of
 * its own, shows the notes as text, and follows the deck when it is moved from there.
 */
import fs from "fs"
import path from "path"
import { test, expect } from "@playwright/test"

const DECK_ID = "e2e-speaker-view"
const VENDOR = path.resolve(__dirname, "..", "..", "sdpm", "vendor", "revealjs")

/** Text for a `<script>` / `<style>`: nothing in it may close the element early. */
function inline(text: string, tag: "script" | "style"): string {
  return tag === "script" ? text.replace(/<\/script/gi, "<\\/script") : text.replace(/<\/style/gi, "<\\/style")
}

const VENDOR_FILES = {
  "reveal.css": path.join(VENDOR, "reveal.css"),
  "reveal.js": path.join(VENDOR, "reveal.js"),
  "plugin/notes.js": path.join(VENDOR, "plugin", "notes.js"),
}

function deckHtml(): string {
  const vendor = (name: keyof typeof VENDOR_FILES) => fs.readFileSync(VENDOR_FILES[name], "utf-8")
  const config = fs.readFileSync(path.join(__dirname, "fixtures", "reveal-config.js"), "utf-8")
  const slide = (title: string, notes: string) =>
    `<section><h1>${title}</h1>${notes ? `<aside class="notes">${notes}</aside>` : ""}</section>`
  return [
    "<!doctype html><html><head><meta charset=\"utf-8\"><title>speaker</title>",
    `<style>${inline(vendor("reveal.css"), "style")}</style></head><body>`,
    "<div class=\"reveal\"><div class=\"slides\">",
    slide("One", "<p>First <b>note</b></p><img src=\"x\" onerror=\"document.title='pwned'\">"),
    slide("Two", "Second note"),
    slide("Three", ""),
    "</div></div>",
    `<script>${inline(vendor("reveal.js"), "script")}</script>`,
    `<script>${inline(vendor("plugin/notes.js"), "script")}</script>`,
    `<script>${inline(config, "script")}</script>`,
    "</body></html>",
  ].join("\n")
}

test.beforeAll(() => {
  const dir = path.resolve(__dirname, ".tmp", "decks", DECK_ID)
  fs.mkdirSync(path.join(dir, "specs"), { recursive: true })
  fs.writeFileSync(path.join(dir, "deck.json"), JSON.stringify({ name: "E2E Speaker Deck", outputFormat: "html" }))
  fs.writeFileSync(path.join(dir, "output.html"), deckHtml()) // nosemgrep: unknown-value-with-script-tag — a test deck built from the repository's own vendored files, written into the e2e sandbox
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
