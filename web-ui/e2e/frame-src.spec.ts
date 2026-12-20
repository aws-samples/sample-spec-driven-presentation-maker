// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * E2E: a deck framed by a Web UI page cannot navigate its frame to another site.
 *
 * The deck's own `<meta>` policy has no say over where its document navigates, and the
 * sandbox lets a frame navigate itself; `frame-src` on the page around it is what stops it
 * (`web-ui` in sdpm/sdpm/engine/html/outer_page_csp.json, served by next.config.ts locally
 * and by CloudFront on the AWS stack). The deck here is served by /api/preview like any local HTML deck, in the
 * player's sandbox, and sends its frame to another origin once it has loaded.
 */
import fs from "fs"
import path from "path"
import { test, expect } from "@playwright/test"

const DECK_ID = "e2e-frame-src"
const ELSEWHERE = "http://127.0.0.1:9/elsewhere"
/** The deck: once loaded, it sends its own frame to ELSEWHERE. A constant, no value put in. */
const DECK_HTML = '<!doctype html><title>away</title><p>deck</p>'
  + '<script>setTimeout(function(){location.href="http://127.0.0.1:9/elsewhere"},300)</script>'
// HTML_PLAYER_SANDBOX of the player (src/deck-surface/slides/HtmlDeckFrame.tsx).
const PLAYER_SANDBOX = "allow-scripts allow-popups allow-popups-to-escape-sandbox"

test.beforeAll(() => {
  expect(DECK_HTML).toContain(ELSEWHERE)
  const dir = path.resolve(__dirname, ".tmp", "decks", DECK_ID)
  fs.mkdirSync(dir, { recursive: true })
  fs.writeFileSync(path.join(dir, "output.html"), DECK_HTML) // nosemgrep: unknown-value-with-script-tag — a constant test document written into the e2e sandbox
})

test("a page's frame-src stops a framed deck navigating its frame elsewhere", async ({ page }) => {
  const response = await page.goto("/decks")
  expect(response!.headers()["content-security-policy"]).toBe("frame-src 'self'")

  // The deck route keeps its own policy (the sandbox), with nothing of the page's added.
  const deck = await page.request.get(`/api/preview/${DECK_ID}/output.html`)
  expect(deck.status()).toBe(200)
  expect(deck.headers()["content-security-policy"]).toBe(`sandbox ${PLAYER_SANDBOX}`)

  // Without the page's frame-src no violation comes, and the frame goes to ELSEWHERE.
  const violation = await page.evaluate(({ src, sandbox }) => new Promise<{ directive: string; blocked: string } | null>((resolve) => {
    setTimeout(() => resolve(null), 10_000)
    document.addEventListener("securitypolicyviolation", (e) => resolve({ directive: e.effectiveDirective, blocked: e.blockedURI }))
    const frame = document.createElement("iframe")
    frame.setAttribute("sandbox", sandbox)
    frame.src = src
    document.body.appendChild(frame)
  }), { src: `/api/preview/${DECK_ID}/output.html`, sandbox: PLAYER_SANDBOX })

  expect(violation).not.toBeNull()
  expect(violation!.directive).toBe("frame-src")
  expect(violation!.blocked).toContain("127.0.0.1:9")
})
