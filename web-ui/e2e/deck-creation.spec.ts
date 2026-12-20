// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * E2E: deck creation happy path (roadmap 2-5b-4), on each agent engine.
 *
 * Home screen → type into its composer and send → stub agent creates a deck
 * and streams tool events → UI navigates to the workspace and shows the
 * slide preview. Exercises the full Local-mode stack: React UI, Next.js
 * API routes, ACP process manager and engine adapters, SSE bridge, and
 * strandsParser. Runs on V3 (the sandbox's engine) first, then switches to
 * V2 through PUT /api/agent/engine, as Settings does. The first text must
 * arrive within 5 s of sending: a start that misses the sdpm server's
 * readiness would wait out its 120 s instead.
 */
import { test, expect, type Page } from "@playwright/test"

/** The workspace URL the stub's deck-created result navigates to (hash routing). */
const DECK_URL = { v2: /#e2e-v2-deck$/, v3: /#e2e-v3-deck$/ } as const

async function createDeck(page: Page, engine: "v2" | "v3") {
  await page.goto("/decks")
  await expect(page.getByRole("heading", { name: "Decks" })).toBeVisible()

  // The home composer, at the stage of the home screen (no New Deck there); it takes the
  // focus once the page has hydrated
  await expect(page.getByRole("button", { name: "New Deck" })).toHaveCount(0)
  const input = page.getByRole("textbox", { name: "Chat message input" })
  await expect(input).toBeFocused({ timeout: 30_000 })

  // Send a message
  await input.fill(`Create a deck about end-to-end testing on ${engine}`)
  await page.getByRole("button", { name: "Send message" }).click()

  // User message and streamed assistant reply appear; the first text comes at once
  const chatLog = page.getByRole("log", { name: "Chat messages" })
  await expect(chatLog).toContainText(`Create a deck about end-to-end testing on ${engine}`)
  await expect(chatLog).toContainText("Creating your deck", { timeout: 5_000 })
  await expect(chatLog).toContainText("Done! Your deck is ready.", { timeout: 30_000 })

  // Deck-created tool result navigates to the workspace (hash routing)
  await expect(page).toHaveURL(DECK_URL[engine], { timeout: 15_000 })

  // Workspace polling picks up the slide — the Slides tab appears with a count
  const slidesTab = page.getByRole("tab", { name: /Slides/ })
  await expect(slidesTab).toBeVisible({ timeout: 30_000 })
  await slidesTab.click()

  // Slide preview renders from the deck the stub wrote to disk: the stage shows slide "intro"
  // (named by its slug, the deck having no outline) and its thumbnail is listed
  await expect(page.getByRole("img", { name: "intro", exact: true }).locator("img")).toBeVisible({ timeout: 30_000 })
  await expect(page.getByRole("button", { name: "Slide 1: intro" })).toBeVisible()
}

test("create deck via chat and see slide preview (V3)", async ({ page }) => {
  await createDeck(page, "v3")
})

test("create deck via chat and see slide preview (V2, after switching the engine)", async ({ page, baseURL }) => {
  const switched = await page.request.put("/api/agent/engine", {
    data: { engine: "v2" },
    headers: { Origin: baseURL! },
  })
  expect(switched.status()).toBe(200)
  expect(await switched.json()).toEqual({ ok: true, engine: "v2" })
  await createDeck(page, "v2")
})
