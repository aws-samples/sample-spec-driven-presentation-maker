// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * E2E: the Present page (`/decks/present/#<deckId>`), in Local mode.
 *
 * The page plays a real reveal.js deck (e2e/fixtures/reveal-deck.ts) filling the window,
 * gives it the keys on load, opens the speaker view, and carries the Web UI pages' frame-src,
 * so a deck that sends its frame to another site is refused.
 *
 * Not here: the sign-in. Local mode has none (AuthProvider renders the page as is); on the
 * AWS stack the page sits in the (authenticated) layout, whose AutoSignin sends a signed-out
 * reader to the sign-in and back to the page. PresentView.test.tsx checks that the route is
 * in that layout.
 */
import { test, expect } from "@playwright/test"
import { revealDeckHtml, writeHtmlDeck } from "./fixtures/reveal-deck"

const DECK_ID = "e2e-present"
const AWAY_ID = "e2e-present-away"
/** Once loaded, it sends its own frame elsewhere. A constant, no value put in. */
const AWAY_HTML = '<!doctype html><title>away</title><p>deck</p>'
  + '<script>setTimeout(function(){location.href="http://127.0.0.1:9/elsewhere"},300)</script>'

test.beforeAll(() => {
  writeHtmlDeck(DECK_ID, "E2E Present Deck", revealDeckHtml([
    { title: "One", notes: "First note" },
    { title: "Two", notes: "Second note" },
  ]))
  writeHtmlDeck(AWAY_ID, "E2E Away Deck", AWAY_HTML)
})

test("Present plays the deck filling the window, with the keys and the speaker view", async ({ page }) => {
  const response = await page.goto(`/decks/present/#${DECK_ID}`)
  expect(response!.headers()["content-security-policy"]).toBe("frame-src 'self'")
  const frame = page.locator('iframe[title="HTML deck: E2E Present Deck"]')
  const deck = page.frameLocator('iframe[title="HTML deck: E2E Present Deck"]')
  await expect(deck.locator("section.present h1")).toHaveText("One", { timeout: 30_000 })
  await expect(frame).toHaveAttribute("sandbox", "allow-scripts allow-popups allow-popups-to-escape-sandbox")
  await expect(page).toHaveTitle("E2E Present Deck")

  // It fills the window.
  const box = (await frame.boundingBox())!
  const view = page.viewportSize()!
  expect(box.width).toBe(view.width)
  expect(box.height).toBeGreaterThan(view.height * 0.9)

  // The keys reach the deck without a click.
  await page.keyboard.press("ArrowRight")
  await expect(deck.locator("section.present h1")).toHaveText("Two")

  const [speaker] = await Promise.all([
    page.waitForEvent("popup"),
    page.getByRole("button", { name: "Speaker view" }).click(),
  ])
  await expect(speaker.getByTestId("speaker-slide")).toHaveText("Slide 2", { timeout: 15_000 })
  await expect(speaker.getByTestId("speaker-notes")).toHaveText("Second note")
  // The address holds the deck id only (Local mode drops the trailing slash the static export keeps).
  expect(page.url()).toMatch(new RegExp(`/decks/present/?#${DECK_ID}$`))
})

test("a deck on the Present page cannot send its frame to another site", async ({ page }) => {
  await page.addInitScript(() => {
    const seen: string[] = []
    ;(window as unknown as { refused: string[] }).refused = seen
    document.addEventListener("securitypolicyviolation", (e) => seen.push(`${e.effectiveDirective} ${e.blockedURI}`))
  })
  await page.goto(`/decks/present/#${AWAY_ID}`)
  await expect.poll(() => page.evaluate(() => (window as unknown as { refused: string[] }).refused), { timeout: 15_000 })
    .toContainEqual(expect.stringMatching(/^frame-src http:\/\/127\.0\.0\.1:9/))
})
