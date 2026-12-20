// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * E2E: the comment tool on a user style's preview (/styles/#<name>).
 *
 * - A direct link to a style renders without a hydration error: the hash is read after mount.
 * - The comment layer is as wide as the slide it covers, and a frame drawn over a part of the
 *   slide is sent with that part's coordinates on the 1920 × 1080 slide (the grid's `1fr`
 *   column once took the iframe's 1,920 px as its minimum width, so the layer was ~1,922 px).
 * - Drawing the first frame opens the chat and keeps the focus in the frame's comment card.
 */
import fs from "fs"
import path from "path"
import { test, expect, type Page } from "@playwright/test"

const STYLE = "e2e-comments"
/** A user style with two 1920 × 1080 slides. A constant, no value put in. */
const STYLE_HTML = [
  "<!doctype html><html><head><meta charset=\"utf-8\"><title>E2E comments</title>",
  "<style>.slide{width:1920px;height:1080px;position:relative;background:#fff}</style></head><body>",
  "<div class=\"slide\"><div class=\"el slide-title\">One</div></div>",
  "<div class=\"slide\"><div class=\"el slide-title\">Two</div></div>",
  "</body></html>",
].join("\n")

test.beforeAll(() => {
  // XDG_CONFIG_HOME of the dev server (playwright.config.ts): the user styles live in sdpm/styles.
  const dir = path.resolve(__dirname, ".tmp", "xdg-config", "sdpm", "styles")
  fs.mkdirSync(dir, { recursive: true })
  fs.writeFileSync(path.join(dir, `${STYLE}.html`), STYLE_HTML)
})

test.use({ viewport: { width: 1440, height: 900 } })

/** Console errors and page errors from the moment the page starts loading. */
function collectErrors(page: Page): string[] {
  const errors: string[] = []
  page.on("console", (m) => { if (m.type() === "error") errors.push(m.text()) })
  page.on("pageerror", (e) => errors.push(e.message))
  return errors
}

async function openStyle(page: Page) {
  await page.goto(`/styles/#${STYLE}`)
  const slide = page.locator('[data-review-slide="1"]')
  await expect(slide).toBeVisible({ timeout: 30_000 })
  return slide
}

const FACE = 'iframe[title="Slide 1"]'
const LAYER = '[data-review-layer="1"]'
const FRAME_A = '[data-review-frame="A"]'

type Box = { x: number; y: number; width: number; height: number }

/**
 * The boxes of the given elements, read together in one frame once they have stayed the same
 * for three frames in a row (null for an element that is not there). The page moves under the
 * test: a hovered slide lifts 2 px over 250 ms, and the first frame opens the chat, whose 0.35 s
 * width transition narrows and re-centres the slides (their scale follows a ResizeObserver a
 * frame later). Separate boundingBox() calls would each read another moment of that.
 */
async function settledBoxes(page: Page, selectors: string[]): Promise<(Box | null)[]> {
  return page.evaluate(async (sels) => {
    const read = () => JSON.stringify(sels.map((s) => {
      const r = document.querySelector(s)?.getBoundingClientRect()
      return r ? { x: r.x, y: r.y, width: r.width, height: r.height } : null
    }))
    const nextFrame = () => new Promise<void>((done) => requestAnimationFrame(() => done()))
    let last = read()
    let same = 0
    for (let i = 0; i < 300 && same < 3; i++) {
      await nextFrame()
      const now = read()
      same = now === last ? same + 1 : 0
      last = now
    }
    if (same < 3) throw new Error(`the layout did not settle: ${last}`)
    return JSON.parse(last)
  }, selectors)
}

/** Turn the comment tool on and drag over the middle half of slide 1 (25 %–75 % each way). */
async function drawMiddleFrame(page: Page) {
  await page.getByTitle("Comment on the slides (C)").click()
  // Hover first and measure once the slide has lifted, so it stays put during the drag.
  await page.locator(LAYER).hover()
  const [face] = await settledBoxes(page, [FACE])
  expect(face).not.toBeNull()
  const at = (fx: number, fy: number) => [face!.x + face!.width * fx, face!.y + face!.height * fy] as const
  await page.mouse.move(...at(0.25, 0.25))
  await page.mouse.down()
  await page.mouse.move(...at(0.5, 0.5), { steps: 4 })
  await page.mouse.move(...at(0.75, 0.75), { steps: 4 })
  await page.mouse.up()
  return face!
}

test("a direct link to a style renders it without a hydration error", async ({ page }) => {
  const errors = collectErrors(page)
  await openStyle(page)
  await expect(page.locator('iframe[title="Slide 2"]')).toBeAttached()
  expect(errors.filter((e) => /hydrat/i.test(e))).toEqual([])
})

test("the comment layer covers the slide, and a frame is sent with the slide's coordinates", async ({ page }) => {
  await openStyle(page)
  await drawMiddleFrame(page)

  // Measured together once the chat has opened and the slides have stopped moving (the hint
  // above the slides goes once a frame is drawn).
  await expect(page.locator('aside.chat-panel[data-open="true"]')).toBeVisible()
  const [faceBox, layer, frame] = await settledBoxes(page, [FACE, LAYER, FRAME_A])
  const face = faceBox!
  expect(layer).not.toBeNull()
  // The layer covers the slide's face (the card's 1 px border aside).
  expect(Math.abs(layer!.width - face.width)).toBeLessThanOrEqual(2)
  expect(Math.abs(layer!.x - face.x)).toBeLessThanOrEqual(1)

  // The frame is drawn over the middle of the slide.
  expect(frame).not.toBeNull()
  expect(Math.abs(frame!.x - (face.x + face.width * 0.25))).toBeLessThanOrEqual(3)
  expect(Math.abs(frame!.width - face.width * 0.5)).toBeLessThanOrEqual(3)

  const card = page.getByRole("dialog", { name: "Comment A" })
  await card.getByRole("textbox").fill("Make this bigger")
  await card.getByRole("textbox").press("Enter")

  const sent = page.waitForRequest((r) => r.method() === "POST" && (r.postData() ?? "").includes("[review:"))
  await page.getByRole("button", { name: "Request changes" }).click()
  const body = (await sent).postData() ?? ""
  // The request's JSON block holds one line per comment: {"name":"A","rect":[x,y,w,h],"text":…}.
  const match = body.replace(/\\"/g, "\"").match(/"name":"A","rect":\[(\d+),(\d+),(\d+),(\d+)\]/)
  expect(match, body.slice(0, 2000)).not.toBeNull()
  const [x, y, w, h] = match!.slice(1).map(Number)
  // The middle half of the 1920 × 1080 slide: [480, 270, 960, 540], within a few slide px.
  for (const [got, want] of [[x, 480], [y, 270], [w, 960], [h, 540]]) expect(Math.abs(got - want)).toBeLessThanOrEqual(8)
})

test("drawing the first frame opens the chat and keeps the focus in the comment card", async ({ page }) => {
  await openStyle(page)
  await drawMiddleFrame(page)
  const editor = page.getByRole("dialog", { name: "Comment A" }).getByRole("textbox")
  await expect(editor).toBeFocused()
  // The chat opens (the frames collect in its input) without taking the focus; the shell
  // focuses its input 360 ms after it opens.
  await expect(page.locator('aside.chat-panel[data-open="true"]')).toBeVisible()
  await page.waitForTimeout(800)
  await expect(editor).toBeFocused()
})
