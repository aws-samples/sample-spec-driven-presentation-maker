// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * E2E: the comment tool on the deck page, in Local mode — draw a frame on the slide, write the
 * comment, Enter, then 修正を依頼 in the tray: the request card shows in the chat.
 *
 * At a deck surface (the preview beside the chat) 1400, 1100, 800 and 700 px wide: the tray
 * sits beside the stage from 1100 px of the surface, under it below that, and the comment card
 * is not cut off by what holds the slide. One request's note carries `[slow]`: the tray says
 * "Change requested" while the stub agent still streams its answer (the tray does not wait for
 * the agent's turn to end).
 *
 * Each width has its own deck, so each has its own chat session. The note names the deck
 * (`deck=<slug>`): the stub agent then writes into that deck instead of making another one.
 */
import fs from "fs"
import path from "path"
import { test, expect, type Page } from "@playwright/test"

const DECKS = path.resolve(__dirname, ".tmp", "decks")
// 1x1 transparent PNG: a preview the stage can show.
const PNG = Buffer.from("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg==", "base64")
const SLUGS = ["intro", "sales", "closing"]
const WIDTHS = [1400, 1100, 800, 700] as const
const SIDE_MIN = 1100

const slugOf = (width: number) => `comments-${width}`
const deckIdOf = (slug: string) => `e2e-v3-${slug}`
const SLOW = "comments-slow"

/** A PPTX deck with an outline and a preview per slide, in the e2e deck sandbox. */
function writeDeck(deckId: string) {
  if (!/^[a-z0-9-]+$/.test(deckId)) throw new Error(`not a test deck id: ${deckId}`)
  const dir = path.join(DECKS, deckId) // nosemgrep: path-join-resolve-traversal — constant test deck ids, checked above, in the sandbox
  for (const sub of ["specs", "slides", "preview"]) fs.mkdirSync(path.join(dir, sub), { recursive: true }) // nosemgrep: path-join-resolve-traversal — under the checked dir
  fs.writeFileSync(path.join(dir, "deck.json"), JSON.stringify({ name: "E2E Comments Deck" })) // nosemgrep: path-join-resolve-traversal — under the checked dir
  fs.writeFileSync(path.join(dir, "specs", "outline.md"), SLUGS.map((slug) => `- [${slug}] The ${slug} slide`).join("\n") + "\n") // nosemgrep: path-join-resolve-traversal — under the checked dir
  for (const slug of SLUGS) {
    fs.writeFileSync(path.join(dir, "slides", `${slug}.json`), JSON.stringify({ slug, elements: [] })) // nosemgrep: path-join-resolve-traversal — constant slugs under the checked dir
    fs.writeFileSync(path.join(dir, "preview", `${slug}.png`), PNG) // nosemgrep: path-join-resolve-traversal — constant slugs under the checked dir
  }
}

test.beforeAll(() => {
  for (const slug of [...WIDTHS.map(slugOf), SLOW]) writeDeck(deckIdOf(slug))
})

/** Open the deck `slug` with the chat beside it, the surface's root `width` px wide. */
async function openAt(page: Page, baseURL: string, slug: string, width: number) {
  // The stub agent names its decks after the engine: these are V3's.
  const switched = await page.request.put("/api/agent/engine", { data: { engine: "v3" }, headers: { Origin: baseURL } })
  expect(switched.status()).toBe(200)
  await page.setViewportSize({ width: width + 440, height: 900 })
  await page.goto(`/decks/#${deckIdOf(slug)}`)
  const root = page.locator("[data-deck-surface]")
  // Local opens a deck on its first spec tab (here the outline's Brief); the slides are a tab away.
  await page.getByRole("tab", { name: /Slides/ }).click({ timeout: 30_000 })
  await expect(page.getByText("1 / 3")).toBeVisible({ timeout: 30_000 })
  const input = page.getByRole("textbox", { name: "Chat message input" })
  if (!(await input.isVisible())) await page.getByRole("button", { name: "Open chat" }).click()
  await expect(input).toBeVisible()
  // The chat takes its width (it may move into place): then size the window so the root is `width`.
  let rootWidth = 0
  await expect.poll(async () => {
    const before = rootWidth
    rootWidth = (await root.boundingBox())!.width
    return before === rootWidth
  }, { timeout: 10_000 }).toBe(true)
  const delta = page.viewportSize()!.width - rootWidth
  await page.setViewportSize({ width: Math.round(width + delta), height: 900 })
  await expect.poll(async () => Math.round((await root.boundingBox())!.width), { timeout: 10_000 }).toBe(width)
  return root
}

/** Turn the tool on, drag a frame on the stage's slide, write `text` and press Enter. */
async function drawComment(page: Page, text: string) {
  await page.getByTitle("Comment on the slides (C)").click()
  const layer = page.locator("[data-review-layer]")
  const box = (await layer.boundingBox())!
  await page.mouse.move(box.x + box.width * 0.55, box.y + box.height * 0.3)
  await page.mouse.down()
  await page.mouse.move(box.x + box.width * 0.75, box.y + box.height * 0.5, { steps: 8 })
  await page.mouse.up()
  const card = page.locator("[data-review-card]")
  await expect(card).toBeVisible()
  await page.getByRole("textbox", { name: "Comment A" }).fill(text)
  return card
}

/** Every corner of `selector`'s box is the topmost thing there: nothing clips or covers it. */
async function wholeOnScreen(page: Page, selector: string) {
  return page.evaluate((sel) => {
    const el = document.querySelector(sel)
    if (!el) return false
    const r = el.getBoundingClientRect()
    const inset = 3
    return [[r.left + inset, r.top + inset], [r.right - inset, r.top + inset], [r.left + inset, r.bottom - inset], [r.right - inset, r.bottom - inset]]
      .every(([x, y]) => el.contains(document.elementFromPoint(x, y)))
  }, selector)
}

for (const width of WIDTHS) {
  test(`a comment drawn on the slide is sent from the tray, at a ${width} px surface`, async ({ page, baseURL }) => {
    const root = await openAt(page, baseURL!, slugOf(width), width)
    const card = await drawComment(page, `Make this bigger (${width})`)
    expect(await wholeOnScreen(page, "[data-review-card]")).toBe(true)
    await page.keyboard.press("Enter")
    await expect(card).toBeHidden()

    // The tray: beside the stage from 1100 px of the surface, under it below that.
    const tray = page.locator("[data-review-tray]")
    const side = width >= SIDE_MIN
    await expect(tray).toHaveAttribute("data-review-tray", side ? "side" : "bottom")
    const trayBox = (await tray.boundingBox())!
    const stageBox = (await page.locator("[data-review-slide]").boundingBox())!
    if (side) expect(trayBox.x).toBeGreaterThanOrEqual(stageBox.x + stageBox.width)
    else expect(trayBox.y).toBeGreaterThanOrEqual(stageBox.y + stageBox.height)
    expect(trayBox.x + trayBox.width).toBeLessThanOrEqual((await root.boundingBox())!.x + width)
    await expect(tray).toContainText("1 comment")

    // The chat counts it above the input; pressing the count opens the tray.
    await page.getByRole("button", { name: "1 unsent comment" }).click()
    await expect(tray).toHaveAttribute("data-open", "true")
    await page.getByRole("textbox", { name: "Note for the whole request" }).fill(`deck=${slugOf(width)}`)

    await page.getByRole("button", { name: "Request changes" }).click()
    const chat = page.getByRole("log", { name: "Chat messages" })
    await expect(chat.locator("[data-review-request-card]")).toBeVisible({ timeout: 15_000 })
    // The card names the slide by its claim in the outline: the page's saved outline reaches it.
    await expect(chat.locator("[data-review-request-card]")).toContainText(`The ${SLUGS[0]} slide`)
    await expect(tray.locator("[data-review-tray-line]")).toHaveText("Change requested")
    await expect(page.getByRole("button", { name: /unsent comment/ })).toHaveCount(0)
    // The note names this deck, so the stub's answer stays with it.
    await expect(chat).toContainText("Done! Your deck is ready.", { timeout: 15_000 })
    expect(new URL(page.url()).hash).toBe(`#${deckIdOf(slugOf(width))}`)
  })
}

test("the tray says the change was requested while the agent still works on it", async ({ page, baseURL }) => {
  await openAt(page, baseURL!, SLOW, 1100)
  await drawComment(page, "Slow one")
  await page.keyboard.press("Enter")
  await page.getByRole("textbox", { name: "Note for the whole request" }).fill(`[slow=60] deck=${SLOW}`)
  await page.getByRole("button", { name: "Request changes" }).click()

  const chat = page.getByRole("log", { name: "Chat messages" })
  await expect(chat.locator("[data-review-request-card]")).toBeVisible({ timeout: 15_000 })
  await expect(page.locator("[data-review-tray-line]")).toHaveText("Change requested")
  // The agent is still streaming (a chunk every 200 ms, 60 of them): its turn has not ended.
  await expect(page.getByRole("button", { name: "Stop generation" })).toBeVisible()
  await expect(page.locator(`[data-review-tray-line]`)).toHaveText("Change requested")
  await page.getByRole("button", { name: "Stop generation" }).click()
})
