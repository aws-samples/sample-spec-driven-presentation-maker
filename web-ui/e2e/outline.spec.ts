// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * E2E: the deck page's outline, in Local mode, on a 7-slide deck with 4 chapters
 * (e2e/fixtures/outline-7.md).
 *
 * The seven rows fit the list at 1400 × 880 with the chat open, each chapter in its own colour;
 * a row moves by its grip and by ⌥↑ / ⌥↓, across chapters; an edit stays while the reader
 * looks at the Brief and nothing is saved until it is sent; sending writes the file with only
 * the edited line changed, keeping a CRLF file's line ends, and the chat shows the message.
 */
import fs from "fs"
import path from "path"
import { test, expect, type Page, type TestInfo } from "@playwright/test"
import { readOutline, writeOutlineDeck } from "./fixtures/outline-deck"

const OUTLINE = fs.readFileSync(path.join(__dirname, "fixtures", "outline-7.md"), "utf-8")
const DECK_NAME = "E2E Outline Deck"
const EDITED = "Edited claim"
/** The line of slide 3, the last slide of chapter 2. */
const SLIDE_3 = OUTLINE.split("\n").find((line) => line.startsWith("- [use-cases] "))!

test.use({ viewport: { width: 1400, height: 880 } })

/** A deck id of this run's own: a repeat or a retry does not open a deck an earlier run's chat turn changed. */
const deckIdFor = (name: string, info: TestInfo) => `e2e-outline-${name}-${info.repeatEachIndex}-${info.retry}`

const list = (page: Page) => page.locator("[data-surface='outline-list']")
const chapter = (page: Page, n: number) => list(page).locator(`section[data-surface='outline-chapter'][data-chapter='${n}']`)
const row = (page: Page, slug: string) => list(page).locator(`li[data-surface='outline-row'][data-slug='${slug}']`)
const unsent = (page: Page) => page.locator("[data-surface='outline-unsent']")

/** Open the deck and its Outline tab; the chat sheet is open beside it. */
async function openOutline(page: Page, deckId: string) {
  await page.goto(`/decks/#${deckId}`)
  await expect(page.getByRole("heading", { name: DECK_NAME, exact: true })).toBeVisible({ timeout: 30_000 })
  const chatInput = page.getByRole("textbox", { name: "Chat message input" })
  await expect(chatInput).toBeFocused()
  await page.getByRole("tab", { name: /Outline/ }).click()
  await expect(list(page).locator("li[data-surface='outline-row']")).toHaveCount(7, { timeout: 15_000 })
  // The chat sheet focuses its input 360 ms after it opens (ChatPanelShell), which can come after
  // the tab click; let it pass before a row or field takes the focus.
  await page.waitForTimeout(800)
}

/** Edit slide 3's claim in place. */
async function editSlide3(page: Page) {
  await row(page, "use-cases").locator("[data-row-button]").dblclick()
  const field = row(page, "use-cases").locator("textarea[name='outline-claim']")
  await expect(field).toBeFocused()
  await field.fill(EDITED)
  await field.press("Enter")
  await expect(row(page, "use-cases").locator("[data-row-button]")).toContainText(EDITED)
}

test("seven rows fit the list with the chat open, four chapters in four colours", async ({ page }, info) => {
  const deckId = deckIdFor("fit", info)
  writeOutlineDeck(deckId, DECK_NAME, OUTLINE)
  await openOutline(page, deckId)

  const box = (await list(page).boundingBox())!
  for (const item of await list(page).locator("li[data-surface='outline-row']").all()) {
    const rowBox = (await item.boundingBox())!
    expect(rowBox.y).toBeGreaterThanOrEqual(box.y)
    expect(rowBox.y + rowBox.height).toBeLessThanOrEqual(box.y + box.height)
  }

  const chapters = list(page).locator("section[data-surface='outline-chapter'][data-chapter]")
  await expect(chapters).toHaveCount(4)
  const colours = await chapters.locator("[data-chapter-band]").evaluateAll((bands) => bands.map((band) => getComputedStyle(band).backgroundColor))
  expect(colours).toHaveLength(4)
  expect(new Set(colours).size).toBe(4)
})

test("a slide dragged by its grip into another chapter is listed there, unsent", async ({ page }, info) => {
  const deckId = deckIdFor("drag", info)
  writeOutlineDeck(deckId, DECK_NAME, OUTLINE)
  await openOutline(page, deckId)

  const grip = page.getByRole("button", { name: "Reorder slide 3" })
  const from = (await grip.boundingBox())!
  const to = (await chapter(page, 3).locator("[data-drop='chapter-end']").boundingBox())!
  await page.mouse.move(from.x + from.width / 2, from.y + from.height / 2)
  await page.mouse.down()
  await page.mouse.move(from.x + from.width / 2, from.y + from.height / 2 + 10, { steps: 3 })
  await page.mouse.move(to.x + to.width / 2, to.y + to.height / 2, { steps: 12 })
  await page.mouse.up()

  await expect(chapter(page, 3).locator("li[data-slug='use-cases']")).toHaveCount(1)
  await expect(chapter(page, 2).locator("li[data-slug='use-cases']")).toHaveCount(0)
  await expect(unsent(page)).toContainText(/unsent changed line/)
})

test("⌥↓ moves a slide across a chapter boundary and ⌥↑ moves it back", async ({ page }, info) => {
  const deckId = deckIdFor("keys", info)
  writeOutlineDeck(deckId, DECK_NAME, OUTLINE)
  await openOutline(page, deckId)
  const slugs = (n: number) => chapter(page, n).locator("li[data-surface='outline-row']").evaluateAll((rows) => rows.map((r) => (r as HTMLElement).dataset.slug))

  const button = row(page, "use-cases").locator("[data-row-button]")
  await button.click()
  await expect(button).toBeFocused()
  await page.keyboard.press("Alt+ArrowDown")
  await expect.poll(() => slugs(3)).toEqual(["use-cases", "restore-flow", "conditions"])
  await expect.poll(() => slugs(2)).toEqual(["what-changed"])
  await expect(button).toBeFocused()

  await page.keyboard.press("Alt+ArrowUp")
  await expect.poll(() => slugs(2)).toEqual(["what-changed", "use-cases"])
  await expect.poll(() => slugs(3)).toEqual(["restore-flow", "conditions"])
  // Down and back up gives the saved text again: nothing is left to send.
  await expect(unsent(page)).toHaveCount(0)
})

test("an edit stays while the reader looks at the Brief, and nothing is saved until it is sent", async ({ page }, info) => {
  const deckId = deckIdFor("tabs", info)
  writeOutlineDeck(deckId, DECK_NAME, OUTLINE)
  const puts: string[] = []
  page.on("request", (request) => { if (request.method() === "PUT" && /\/specs\/outline/.test(request.url())) puts.push(request.url()) })
  await openOutline(page, deckId)

  await editSlide3(page)
  await expect(unsent(page)).toHaveText("2 unsent changed lines")
  await page.getByRole("tab", { name: /Brief/ }).click()
  await expect(list(page)).toHaveCount(0)
  await page.getByRole("tab", { name: /Outline/ }).click()
  await expect(row(page, "use-cases").locator("[data-row-button]")).toContainText(EDITED)
  await expect(unsent(page)).toHaveText("2 unsent changed lines")
  expect(puts).toEqual([])
  expect(readOutline(deckId)).toBe(OUTLINE)
})

for (const eol of ["\n", "\r\n"] as const) {
  const name = eol === "\n" ? "LF" : "CRLF"
  test(`sending writes only the edited line and the chat shows the message (${name})`, async ({ page }, info) => {
    const deckId = deckIdFor(`send-${name.toLowerCase()}`, info)
    const source = OUTLINE.replace(/\n/g, eol)
    writeOutlineDeck(deckId, DECK_NAME, source)
    await openOutline(page, deckId)

    await editSlide3(page)
    await page.getByRole("button", { name: /^Send changes/ }).click()

    const expected = source.replace(SLIDE_3 + eol, `- [use-cases] ${EDITED}${eol}`)
    expect(expected).not.toBe(source)
    await expect.poll(() => readOutline(deckId), { timeout: 15_000 }).toBe(expected)
    if (eol === "\r\n") expect(readOutline(deckId).split("\n").slice(0, -1).every((line) => line.endsWith("\r"))).toBe(true)
    await expect(page.getByRole("log", { name: "Chat messages" })).toContainText("Edited and sent outline", { timeout: 15_000 })
  })
}
