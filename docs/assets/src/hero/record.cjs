// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * Recorder for the README key visual. Run by replay.py, not by hand:
 *
 *   node record.cjs <plan.json>
 *
 * Opens the Local Web UI on the replay deck, closes the chat panel (plan.close_chat, the
 * button's name) so the deck has the window, chooses the Slides tab (plan.slides_tab, a name
 * regex: no slide is built yet, so the deck opens on the Brief tab), waits for the first
 * slide's thumbnail (plan.first_thumbnail, a name regex), starts a CDP screencast and runs
 * the plan's actions in order:
 *
 *   {"place": [[src, dst], ...], "pin": "<thumbnail name regex>", "show_ms": N?, "tail_cut_ms": N?}
 *       Copy compose payloads into the deck (the Web UI picks them up on its next poll and the
 *       stage draws the slide on it), then wait until no drawing is on screen. While it waits,
 *       the pinned slide's thumbnail is chosen again every 800 ms: the stage moves to a slide
 *       that changed unless the reader chose a slide in the last 3 s, and the next poll can be
 *       up to 6 s away. The idle stretch between placing and the drawing starting is cut; so is
 *       everything after the first show_ms of the drawing (when given), or the last tail_cut_ms
 *       of it.
 *   {"pick": "<thumbnail name regex>", "show_ms": N?, "tail_cut_ms": N?}
 *       Choose a slide by its thumbnail: the stage draws the slide's build it has not shown
 *       yet. Waits and cuts as `place` does.
 *   {"speed": F}           the GIF plays the recording from here on F times faster
 *   {"sleep": N}
 *
 * A drawing is on screen while the stage holds an element marked data-agent-drawing
 * (web-ui/src/deck-surface/slides/agentAnimation.ts). Thumbnails are chosen with a click
 * event, not the mouse, so no hover state shows in the frames.
 *
 * Writes every frame to plan.frames_dir and a frames.json with the frame times, the cuts
 * (idle / trim) and the speed changes; replay.py turns that into the GIF.
 *
 * Playwright comes from web-ui/node_modules (plan.webui).
 */

const fs = require("fs")
const path = require("path")

const plan = JSON.parse(fs.readFileSync(process.argv[2], "utf8"))
const { chromium } = require(path.join(plan.webui, "node_modules", "playwright"))

const now = () => Date.now() / 1000
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms))

/** Copy through a temporary name so the poller never reads a half-written payload. */
function place(src, dst) {
  fs.mkdirSync(path.dirname(dst), { recursive: true })
  const tmp = `${dst}.part`
  fs.copyFileSync(src, tmp)
  fs.renameSync(tmp, dst)
}

async function waitFor(check, timeoutMs, label) {
  const start = Date.now()
  while (Date.now() - start < timeoutMs) {
    if (await check()) return
    await sleep(40)
  }
  throw new Error(`timed out waiting for ${label}`)
}

;(async () => {
  // Without the flag, headless Chrome's screencast sends frames at 1x whatever the context's
  // deviceScaleFactor.
  const browser = await chromium.launch({
    headless: true,
    channel: "chrome",
    args: [`--force-device-scale-factor=${plan.scale}`],
  })
  const context = await browser.newContext({
    viewport: { width: plan.viewport[0], height: plan.viewport[1] },
    deviceScaleFactor: plan.scale,
    locale: plan.locale,
    colorScheme: "dark",
  })
  await context.addInitScript(({ uiLocale }) => {
    try { localStorage.setItem("sdpm-locale", uiLocale) } catch { /* ignore */ }
    // Next.js dev-mode indicator; not part of the app.
    const hide = () => {
      const style = document.createElement("style")
      style.textContent = "nextjs-portal{display:none!important}"
      document.head.appendChild(style)
    }
    if (document.head) hide()
    else document.addEventListener("DOMContentLoaded", hide)
  }, { uiLocale: plan.ui_locale })
  const page = await context.newPage()

  // Warm-up load: the dev server compiles the route on first request.
  await page.goto(plan.url, { waitUntil: "networkidle", timeout: 120000 })
  await page.reload({ waitUntil: "networkidle", timeout: 120000 })
  await page.getByRole("button", { name: plan.close_chat, exact: true }).click()
  await page.getByRole("tab", { name: new RegExp(plan.slides_tab) }).click() // nosemgrep: detect-non-literal-regexp — anchored, re.escape()d pattern replay.py builds from its fixed story table
  // The slides are listed (not built yet): the first thumbnail is there to choose.
  await page.getByRole("button", { name: new RegExp(plan.first_thumbnail) }).waitFor()
  await page.waitForTimeout(2500)
  await page.mouse.move(plan.viewport[0] - 2, plan.viewport[1] - 2)

  const cdp = await context.newCDPSession(page)
  const frames = []
  fs.mkdirSync(plan.frames_dir, { recursive: true })
  cdp.on("Page.screencastFrame", (event) => {
    const file = path.join(plan.frames_dir, `f${String(frames.length).padStart(5, "0")}.png`)
    fs.writeFileSync(file, Buffer.from(event.data, "base64"))
    frames.push({ file, t: now() })
    cdp.send("Page.screencastFrameAck", { sessionId: event.sessionId }).catch(() => {})
  })
  await cdp.send("Page.startScreencast", {
    format: "png",
    maxWidth: plan.viewport[0] * plan.scale,
    maxHeight: plan.viewport[1] * plan.scale,
    everyNthFrame: 1,
  })

  const cuts = []
  const speeds = []
  let firstAnimation = null
  const t0 = now()
  await sleep(plan.hold_start_ms)

  const thumbnail = (name) => page.getByRole("button", { name: new RegExp(name) }) // nosemgrep: detect-non-literal-regexp — anchored, re.escape()d patterns replay.py builds from its fixed story table
  const choose = (name) => thumbnail(name).dispatchEvent("click")
  let lastPin = 0
  const drawings = async (pin) => {
    if (pin && Date.now() - lastPin >= 800) {
      lastPin = Date.now()
      await choose(pin)
    }
    return page.locator("[data-slide-scroller] [data-agent-drawing]").count()
  }
  /** From `startAt` (the file placed, the slide chosen): wait for the drawing, then for its end, and cut. */
  const drawn = async (label, action, startAt, pin) => {
    await waitFor(async () => (await drawings(pin)) > 0, 20000, `${label} drawing start`)
    const startedAt = now()
    firstAnimation ??= startedAt
    cuts.push([startAt, startedAt, "idle"])
    // Done when no drawing has been on screen for 400 ms.
    let quietSince = null
    await waitFor(async () => {
      if ((await drawings(pin)) > 0) { quietSince = null; return false }
      quietSince ??= now()
      return now() - quietSince >= 0.4
    }, 90000, `${label} drawing end`)
    const doneAt = now()
    if (action.show_ms) cuts.push([startedAt + action.show_ms / 1000, doneAt, "trim"])
    else cuts.push([quietSince - (action.tail_cut_ms ?? 0) / 1000, doneAt, "trim"])
    return quietSince - startedAt
  }
  for (const [index, action] of plan.actions.entries()) {
    const label = `action ${index + 1}`
    if (action.place) {
      const placedAt = now()
      if (action.pin) await choose(action.pin)
      for (const [src, dst] of action.place) place(src, dst)
      const took = await drawn(label, action, placedAt, action.pin)
      console.log(`${label}: placed ${action.place.length} file(s), drew ${took.toFixed(1)} s`)
    } else if (action.pick) {
      const pickedAt = now()
      await choose(action.pick)
      const took = await drawn(label, action, pickedAt, null)
      console.log(`${label}: chose ${action.pick}, drew ${took.toFixed(1)} s`)
    } else if (action.speed) {
      speeds.push([now(), action.speed])
    } else if (action.sleep) {
      await sleep(action.sleep)
    }
  }
  const end = now()
  await cdp.send("Page.stopScreencast")
  await sleep(300)

  fs.writeFileSync(
    path.join(plan.frames_dir, "frames.json"),
    JSON.stringify({ t0, end, first_animation: firstAnimation, frames, cuts, speeds }, null, 1),
  )
  console.log(`recorded ${frames.length} frames over ${(end - t0).toFixed(1)} s`)
  await browser.close()
})().catch((error) => {
  console.error(error)
  process.exit(1)
})
