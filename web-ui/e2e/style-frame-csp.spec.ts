// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * E2E: a style's HTML loads nothing from outside, on every Web UI surface that shows a style.
 *
 * Every style frame is a `srcdoc` frame, and the page around it names only `frame-src`, so
 * the frame's own document carries the style frames' policy (deck-surface/ui/styleFrame.ts, the
 * `style-frame` entry of sdpm/sdpm/engine/html/outer_page_csp.json). The styles here are the
 * payloads in tests/fixtures/style_frame/payloads.json: the HTML that got past the PR 2 style
 * check in its review and made Chrome fetch outside URLs, and what only a policy can stop. They
 * point at an outside server this test runs (another origin), which counts every request and
 * every connection.
 *
 * Each payload is a user style twice: as it is (`sfp-w-<id>`, no `.slide`, so shown whole) and
 * as the one slide of a style (`sfp-s-<id>`); `sfp-slides` holds every payload as a slide of its
 * own. For each surface the test opens the frames, checks that each one's document opens with
 * the policy, and that the outside server heard nothing. Then it shows the same documents
 * without the policy, in frames with the same sandbox on the same page, and waits for the
 * outside server to hear every payload that loads under the page's policy alone
 * (`loadsWithoutPolicy`): what the test would have seen before.
 *
 * Surfaces: the styles page's cards (W1) and a style's preview (W2); the deck page's Art
 * direction gallery (W3), a style's preview there (W4) and the deck's own art direction (W5);
 * the chat's `/` picker (W6, whose style thumbnail the choice chips share).
 */
import fs from "fs"
import http from "http"
import type { AddressInfo } from "net"
import path from "path"
import { test, expect, type Locator, type Page } from "@playwright/test"
import { STYLE_FRAME_POLICY, styleFrameDoc } from "../src/deck-surface/ui/styleFrame"
import { writeHtmlDeck } from "./fixtures/reveal-deck"

type Payload = { id: string; html: string; loadsWithoutPolicy: boolean }
const FIXTURE = path.resolve(__dirname, "..", "..", "tests", "fixtures", "style_frame", "payloads.json")
const { payloads } = JSON.parse(fs.readFileSync(FIXTURE, "utf-8")) as { payloads: Payload[] }
const META = `<meta http-equiv="Content-Security-Policy" content="${STYLE_FRAME_POLICY}">`
const STYLES_DIR = path.resolve(__dirname, ".tmp", "xdg-config", "sdpm", "styles")
const DECKS_DIR = path.resolve(__dirname, ".tmp", "decks")
const SLIDES = "sfp-slides"
const GALLERY_DECK = "sfp-deck-gallery"
const SLIDES_DECK = "sfp-deck-slides"
const wholeDeck = (id: string) => `sfp-deck-w-${id}`
/** A deck that is only somewhere to show an art direction. A constant, no value put in. */
const DECK_HTML = "<!doctype html><title>deck</title><p>deck</p>"
const SETTLE_MS = 1500

// The outside server: every request (by the payload id that starts its path) and connection.
let server: http.Server
let OUT = ""
let heard: string[] = []
let connections = 0

function listen(): Promise<void> {
  server = http.createServer((req, res) => {
    heard.push((req.url ?? "/").slice(1).split(/[/.?]/)[0])
    res.end()
  })
  server.on("connection", () => { connections += 1 })
  return new Promise((resolve) => server.listen(0, "127.0.0.1", () => {
    OUT = `http://127.0.0.1:${(server.address() as AddressInfo).port}`
    resolve()
  }))
}

function forget() {
  server.closeAllConnections()
  heard = []
  connections = 0
}

const whole = (p: Payload) => p.html.replaceAll("{OUT}", OUT)
/** The payload in a slide; its `</body>` would end the slide early (splitStyleSlides). */
const inSlide = (p: Payload) => `<div class="slide">${whole(p).replaceAll("</body>", "")}</div>`
const oneSlide = (p: Payload) => `<!DOCTYPE html><html><head><title>${p.id}</title></head><body>${inSlide(p)}</body></html>`
const allSlides = () => `<!DOCTYPE html><html><head><title>slides</title></head><body>${payloads.map(inSlide).join("\n")}</body></html>`

function writeStyle(name: string, html: string) {
  fs.writeFileSync(path.join(STYLES_DIR, `${name}.html`), html) // nosemgrep: unknown-value-with-script-tag, path-join-resolve-traversal — fixture payloads written into the e2e sandbox
}

function writeArtDeck(id: string, html: string | null) {
  writeHtmlDeck(id, id, DECK_HTML)
  if (html !== null) fs.writeFileSync(path.join(DECKS_DIR, id, "specs", "art-direction.html"), html) // nosemgrep: unknown-value-with-script-tag, path-join-resolve-traversal — fixture payloads written into the e2e sandbox
}

test.describe.configure({ mode: "serial" })
test.use({ viewport: { width: 1440, height: 900 } })

test.beforeAll(async () => {
  await listen()
  fs.mkdirSync(STYLES_DIR, { recursive: true })
  for (const p of payloads) {
    writeStyle(`sfp-w-${p.id}`, whole(p))
    writeStyle(`sfp-s-${p.id}`, oneSlide(p))
    writeArtDeck(wholeDeck(p.id), whole(p))
  }
  writeStyle(SLIDES, allSlides())
  writeArtDeck(SLIDES_DECK, allSlides())
  writeArtDeck(GALLERY_DECK, null)
})

test.afterAll(async () => {
  for (const f of fs.readdirSync(STYLES_DIR)) if (f.startsWith("sfp-")) fs.rmSync(path.join(STYLES_DIR, f))
  for (const d of fs.readdirSync(DECKS_DIR)) if (d.startsWith("sfp-")) fs.rmSync(path.join(DECKS_DIR, d), { recursive: true })
  await new Promise((resolve) => server.close(resolve))
})

/** `text` as a regular expression that matches it literally. */
const escapeRegExp = (text: string) => text.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")

/** The payload ids a document's URLs name. */
function idsIn(doc: string): string[] {
  const out = new Set<string>()
  for (const m of doc.matchAll(new RegExp(`${escapeRegExp(OUT)}/([\\w-]+)`, "g"))) out.add(m[1])
  return [...out]
}

type Shown = { srcdoc: string; sandbox: string }

/** Every frame `frames` finds, scrolled to (lazy ones load then) and loaded. */
async function load(frames: Locator, atLeast: number): Promise<Shown[]> {
  await expect.poll(() => frames.count(), { timeout: 30_000 }).toBeGreaterThanOrEqual(atLeast)
  const shown: Shown[] = []
  for (const frame of await frames.all()) {
    await frame.scrollIntoViewIfNeeded()
    await (await frame.elementHandle())!.contentFrame().then((f) => f!.waitForLoadState("load"))
    shown.push({ srcdoc: (await frame.getAttribute("srcdoc"))!, sandbox: (await frame.getAttribute("sandbox"))! })
  }
  return shown
}

/**
 * What a surface shows holds: each frame's document opens with the policy and nothing reaches
 * the outside server. Shown again without the policy, the payloads that load under the page's
 * policy alone reach it.
 */
async function holds(page: Page, shown: Shown[], surface: string) {
  for (const { srcdoc } of shown) {
    expect(srcdoc.includes(META), `${surface}: a frame without the policy`).toBe(true)
    expect(styleFrameDoc(srcdoc.replace(META, "")), `${surface}: the policy is not first`).toBe(srcdoc)
  }
  await page.waitForTimeout(SETTLE_MS)
  expect({ surface, heard, connections }).toEqual({ surface, heard: [], connections: 0 })

  const expected = [...new Set(shown.flatMap((s) => idsIn(s.srcdoc)))]
    .filter((id) => payloads.find((p) => p.id === id)!.loadsWithoutPolicy)
  expect(expected.length, `${surface}: no payload that would load`).toBeGreaterThan(0)
  await page.evaluate((docs) => {
    for (const { srcdoc, sandbox } of docs) {
      const frame = document.createElement("iframe")
      frame.setAttribute("sandbox", sandbox)
      frame.setAttribute("data-control", "")
      frame.style.cssText = "position:fixed;left:0;top:0;width:320px;height:180px;z-index:9999;pointer-events:none"
      frame.srcdoc = srcdoc
      document.body.appendChild(frame)
    }
  }, shown.map((s) => ({ sandbox: s.sandbox, srcdoc: s.srcdoc.replace(META, "") })))
  await expect.poll(() => expected.filter((id) => !heard.includes(id)), { timeout: 20_000, message: `${surface}: the control` }).toEqual([])
  await page.evaluate(() => document.querySelectorAll("iframe[data-control]").forEach((f) => f.remove()))
  forget()
}

const ALL = payloads.length
const STYLE_NAMES = 2 * ALL + 1

test("W1: the styles page's cards", async ({ page }) => {
  test.setTimeout(180_000)
  forget()
  await page.goto("/styles/")
  // Every card, the bundled styles' too.
  const shown = await load(page.locator("iframe[srcdoc]"), STYLE_NAMES + 18)
  expect(shown.filter((s) => idsIn(s.srcdoc).length > 0).length).toBe(STYLE_NAMES)
  await holds(page, shown, "W1")
})

test("W2: a style's preview on the styles page", async ({ page }) => {
  test.setTimeout(300_000)
  forget()
  await page.goto(`/styles/#${SLIDES}`)
  const slides = await load(page.locator('iframe[title^="Slide "]'), ALL)
  expect(slides).toHaveLength(ALL)
  await holds(page, slides, "W2 slides")
  const wholes: Shown[] = []
  for (const p of payloads) {
    await page.goto("about:blank")
    await page.goto(`/styles/#sfp-w-${p.id}`)
    wholes.push(...await load(page.locator('iframe[title="Style Preview"]'), 1))
  }
  await page.goto("/styles/")
  await holds(page, wholes, "W2 whole")
})

/** A deck's Art direction tab (the deck surface's). */
async function artDirection(page: Page, deck: string) {
  await page.goto("about:blank")
  await page.goto(`/decks/#${deck}`)
  await page.getByRole("tab", { name: /Art direction/ }).click({ timeout: 30_000 })
}

/** The frames of a style's slides in the deck surface (`StyleSlides`: "{name}: slide {number}"). */
const slidesOf = (page: Page, name: string) => page.locator(`iframe[title^=${JSON.stringify(`${name}: slide `)}]`)
/** What the deck surface names the deck's own style (deckSurface.art.deckStyle). */
const DECK_STYLE = "This deck's style"

test("W3 and W4: the deck page's style gallery and a style's preview there", async ({ page }) => {
  test.setTimeout(300_000)
  forget()
  await artDirection(page, GALLERY_DECK)
  const cards = await load(page.locator('iframe[title^="sfp-"]'), STYLE_NAMES)
  await holds(page, cards, "W3")

  const card = (name: string) => page.getByRole("button", { name: `Preview the ${name} style` })
  const back = page.getByRole("button", { name: "Back", exact: true })
  await card(SLIDES).click()
  const slides = await load(slidesOf(page, SLIDES), ALL)
  await holds(page, slides, "W4 slides")
  await back.click()
  const wholes: Shown[] = []
  for (const p of payloads) {
    await card(`sfp-w-${p.id}`).click()
    wholes.push(...await load(slidesOf(page, `sfp-w-${p.id}`), 1))
    await back.click()
  }
  await holds(page, wholes, "W4 whole")
})

test("W5: the deck's own art direction", async ({ page }) => {
  test.setTimeout(300_000)
  forget()
  await artDirection(page, SLIDES_DECK)
  const slides = await load(slidesOf(page, DECK_STYLE), ALL)
  await holds(page, slides, "W5 slides")
  const wholes: Shown[] = []
  for (const p of payloads) {
    await artDirection(page, wholeDeck(p.id))
    wholes.push(...await load(slidesOf(page, DECK_STYLE), 1))
  }
  await holds(page, wholes, "W5 whole")
})

test("W6: the chat's / picker", async ({ page }) => {
  test.setTimeout(180_000)
  forget()
  await page.goto("/decks")
  const input = page.getByRole("textbox", { name: "Chat message input" })
  await expect(input).toBeFocused({ timeout: 30_000 })
  await input.pressSequentially("/sfp-")
  const listbox = page.getByRole("listbox", { name: "Prompt, template, style and format suggestions" })
  const options = listbox.getByRole("option")
  await expect.poll(() => options.count(), { timeout: 15_000 }).toBe(STYLE_NAMES)
  // A thumbnail is drawn once its card is on screen.
  for (const option of await options.all()) await option.scrollIntoViewIfNeeded()
  const thumbs = await load(listbox.locator("iframe"), STYLE_NAMES)
  await holds(page, thumbs, "W6")
})
