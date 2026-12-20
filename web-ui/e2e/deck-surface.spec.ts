// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * E2E: the deck surface's root on the deck page, in Local mode, at 1400 × 900 with the chat open.
 *
 * - A deck with previews opens on the Slides tab, and the stage shows the slide.
 * - While the outline has an unsent edit, the agent starting to compose does not take the tab
 *   away: the Outline tab stays with its edit, the Slides tab gets a dot, and opening it clears the dot.
 * - A deck that cannot be read says it is loading, then that it could not be loaded, with Reload.
 */
import fs from "fs"
import path from "path"
import { test, expect, type Page } from "@playwright/test"
import { outlineDeckDir, writeOutlineDeck } from "./fixtures/outline-deck"

// 1x1 transparent PNG: a preview the stage can show.
const PNG = Buffer.from("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg==", "base64")
const OUTLINE = ["# Surface", "", "## Opening", "", "- [intro] The intro slide", "", "- [closing] The closing slide", ""].join("\n")

test.use({ viewport: { width: 1400, height: 900 } })

/** The stub agent names the decks it writes into after the engine: these are V3's. */
async function useV3(page: Page, baseURL: string) {
  const switched = await page.request.put("/api/agent/engine", { data: { engine: "v3" }, headers: { Origin: baseURL } })
  expect(switched.status()).toBe(200)
}

const tab = (page: Page, name: string) => page.locator(`[data-surface='tab'][data-tab='${name}']`)

test("a deck with previews opens on the Slides tab, and the stage shows the slide", async ({ page }) => {
  const deckId = "e2e-v3-surface-previews"
  const dir = writeOutlineDeck(deckId, "E2E Surface Previews", OUTLINE)
  for (const sub of ["slides", "preview"]) fs.mkdirSync(path.join(dir, sub), { recursive: true }) // nosemgrep: path-join-resolve-traversal — under the sandbox's checked deck dir
  for (const slug of ["intro", "closing"]) {
    fs.writeFileSync(path.join(dir, "slides", `${slug}.json`), JSON.stringify({ slug, elements: [] })) // nosemgrep: path-join-resolve-traversal — constant slugs under the checked dir
    fs.writeFileSync(path.join(dir, "preview", `${slug}.png`), PNG) // nosemgrep: path-join-resolve-traversal — constant slugs under the checked dir
  }
  await page.goto(`/decks/#${deckId}`)
  await expect(page.getByRole("heading", { name: "E2E Surface Previews", exact: true })).toBeVisible({ timeout: 30_000 })
  await expect(tab(page, "slides")).toHaveAttribute("aria-selected", "true")
  await expect(page.locator("[data-surface='stage'] img")).toBeVisible({ timeout: 30_000 })
  await expect(page.getByText("1 / 2")).toBeVisible()
})

test("while the outline has an unsent edit, composing leaves the Outline tab and puts a dot on Slides", async ({ page, baseURL }) => {
  await useV3(page, baseURL!)
  const deckId = "e2e-v3-surface-held"
  writeOutlineDeck(deckId, "E2E Surface Held", OUTLINE)
  await page.goto(`/decks/#${deckId}`)
  await expect(page.getByRole("heading", { name: "E2E Surface Held", exact: true })).toBeVisible({ timeout: 30_000 })
  const chatInput = page.getByRole("textbox", { name: "Chat message input" })
  await expect(chatInput).toBeFocused()
  // The chat sheet takes the focus 360 ms after it opens; let that pass before a row takes it.
  await page.waitForTimeout(800)

  await tab(page, "outline").click()
  const row = page.locator("li[data-surface='outline-row'][data-slug='intro']")
  await row.locator("[data-row-button]").dblclick()
  const field = row.locator("textarea[name='outline-claim']")
  await field.fill("An edit not sent")
  await field.press("Enter")
  await expect(page.locator("[data-surface='outline-unsent']")).toBeVisible()

  await chatInput.fill("[compose] deck=surface-held")
  await expect(chatInput).toHaveValue("[compose] deck=surface-held")
  await page.getByRole("button", { name: "Send message" }).click()
  const chat = page.getByRole("log", { name: "Chat messages" })
  await expect(chat).toContainText("The composers are on it.", { timeout: 15_000 })

  await expect(tab(page, "slides").locator("[data-mark='held']")).toBeVisible({ timeout: 15_000 })
  await expect(tab(page, "outline")).toHaveAttribute("aria-selected", "true")
  await expect(row.locator("[data-row-button]")).toContainText("An edit not sent")
  await expect(page.locator("[data-surface='outline-unsent']")).toBeVisible()
  expect(fs.readFileSync(path.join(outlineDeckDir(deckId), "specs", "outline.md"), "utf-8")).toBe(OUTLINE) // nosemgrep: path-join-resolve-traversal — under the checked dir

  await tab(page, "slides").click()
  await expect(tab(page, "slides")).toHaveAttribute("aria-selected", "true")
  await expect(tab(page, "slides").locator("[data-mark='held']")).toHaveCount(0)
})

test("a deck that cannot be read says it is loading, then that it could not be loaded, with Reload", async ({ page }) => {
  await page.goto("/decks/#e2e-missing-deck")
  await expect(page.getByText("Loading the deck…")).toBeVisible({ timeout: 30_000 })
  await expect(page.locator("[data-surface='root'][data-state='loading'] [data-surface='tab']")).toHaveCount(4)
  await expect(page.getByText("Couldn't load the deck")).toBeVisible({ timeout: 20_000 })
  await expect(page.getByRole("button", { name: "Reload" })).toBeVisible()
  await page.getByRole("button", { name: "Reload" }).click()
  await expect(page.getByText("Couldn't load the deck")).toBeVisible()
})
