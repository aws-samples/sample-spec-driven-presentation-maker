// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * E2E: the Web UI pages carry what they may load as Content-Security-Policy-Report-Only
 * (`web-ui-report-only` in sdpm/sdpm/engine/html/outer_page_csp.json), and loading them
 * reports nothing.
 *
 * A Report-Only policy blocks nothing but still fires `securitypolicyviolation` and logs the
 * miss in the console, so a page that loads something the policy leaves out shows up here
 * before a follow-up enforces it. The style previews are srcdoc frames and inherit the page's
 * policy, so the Styles page counts their reports too (console messages come from every frame).
 * Local mode only: the AWS stack's {backends} (API Gateway, Cognito, AgentCore) are checked on
 * a deployed stack, not here.
 */
import { test, expect, type Page } from "@playwright/test"
import { revealDeckHtml, writeHtmlDeck } from "./fixtures/reveal-deck"

const DECK_ID = "e2e-csp-report-only"

test.beforeAll(() => {
  writeHtmlDeck(DECK_ID, "E2E CSP Deck", revealDeckHtml([
    { title: "One", notes: "First note" },
    { title: "Two", notes: "Second note" },
  ]))
})

/** Every report from the page and its frames: violation events, and the console lines Chrome logs for them. */
async function collectReports(page: Page): Promise<string[]> {
  const reports: string[] = []
  page.on("console", (msg) => {
    if (/Content Security Policy|Content-Security-Policy/i.test(msg.text())) reports.push(`console: ${msg.text()}`)
  })
  await page.exposeFunction("__cspReport", (line: string) => { reports.push(line) })
  await page.addInitScript(() => {
    document.addEventListener("securitypolicyviolation", (e) => {
      const report = (window as unknown as { __cspReport?: (line: string) => void }).__cspReport
      report?.(`${e.disposition} ${e.effectiveDirective} ${e.blockedURI} (${location.href})`)
    })
  })
  return reports
}

test("the main pages carry the Report-Only load policy and report nothing", async ({ page }) => {
  const reports = await collectReports(page)

  const response = await page.goto("/decks")
  const policy = response!.headers()["content-security-policy-report-only"]
  expect(policy).toContain("default-src 'self'")
  expect(policy).toContain("connect-src 'self'")
  expect(policy).toContain("object-src 'none'; base-uri 'none'")
  // The enforced policy is unchanged.
  expect(response!.headers()["content-security-policy"]).toBe("frame-src 'self'")
  await expect(page.getByRole("textbox").first()).toBeVisible({ timeout: 30_000 })

  // A deck: the player frame, thumbnails and the chat panel.
  await page.goto(`/decks/#${DECK_ID}`)
  await expect(page.getByRole("heading", { name: "E2E CSP Deck" })).toBeVisible({ timeout: 30_000 })
  await page.getByRole("tab", { name: "Slides" }).click()
  await expect(page.locator("main iframe").first()).toBeAttached({ timeout: 30_000 })
  await page.waitForLoadState("networkidle")

  // Styles: the previews are srcdoc frames (StyleCard, StyleSlidePreview) that inherit the policy.
  await page.goto("/styles")
  await expect(page.locator("iframe[srcdoc]").first()).toBeAttached({ timeout: 30_000 })

  for (const path of ["/templates", "/prompts", "/"]) {
    await page.goto(path)
    await page.waitForLoadState("networkidle")
  }

  // Present: the deck fills the window.
  await page.goto(`/present/#${DECK_ID}`)
  await expect(page.frameLocator('iframe[title="HTML deck: E2E CSP Deck"]').locator("section.present h1"))
    .toHaveText("One", { timeout: 30_000 })
  await page.waitForLoadState("networkidle")

  expect(reports).toEqual([])
})
