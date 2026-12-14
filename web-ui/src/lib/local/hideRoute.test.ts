// @vitest-environment node
// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/** The local hide routes write state.json `hidden_builtins`, which the local MCP server reads. */
import fs from "fs"
import os from "os"
import path from "path"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { BUNDLED_STYLES_DIR, BUNDLED_TEMPLATES_DIR } from "./sdpmPaths"
import { setHidden } from "./hideRoute"

const builtin = (dir: string, ext: string) => fs.readdirSync(dir).filter(f => f.endsWith(ext)).map(f => f.slice(0, -ext.length)).sort()

function post(body: unknown): Request {
  return new Request("http://127.0.0.1:3000/api/styles/hide", {
    method: "POST",
    headers: { origin: "http://127.0.0.1:3000", "content-type": "application/json" },
    body: JSON.stringify(body),
  })
}

describe("local hide route", () => {
  let tmp: string
  const state = () => JSON.parse(fs.readFileSync(path.join(tmp, "sdpm", "state.json"), "utf-8"))

  beforeEach(() => {
    tmp = fs.mkdtempSync(path.join(os.tmpdir(), "sdpm-hide-")) // nosemgrep: path-join-resolve-traversal — constant prefix
    vi.stubEnv("XDG_CONFIG_HOME", tmp)
    vi.stubEnv("APPDATA", tmp)
  })

  afterEach(() => {
    vi.unstubAllEnvs()
    fs.rmSync(tmp, { recursive: true, force: true })
  })

  it("hides and shows a built-in style, keeping the other kind", async () => {
    const [first] = builtin(BUNDLED_STYLES_DIR, ".html")
    fs.mkdirSync(path.join(tmp, "sdpm"), { recursive: true })
    fs.writeFileSync(path.join(tmp, "sdpm", "state.json"), JSON.stringify({ hidden_builtins: { templates: ["x"] } }))
    const res = await setHidden(post({ name: first, hidden: true }), "styles")
    expect(await res.json()).toEqual({ ok: true, hidden: [first] })
    expect(state().hidden_builtins).toEqual({ templates: ["x"], styles: [first] })
    await setHidden(post({ name: first, hidden: false }), "styles")
    expect(state().hidden_builtins).toEqual({ templates: ["x"], styles: [] })
  })

  it("refuses an own style, a malformed body and the last visible template", async () => {
    fs.mkdirSync(path.join(tmp, "sdpm", "styles"), { recursive: true })
    fs.writeFileSync(path.join(tmp, "sdpm", "styles", "mine.html"), "<title>Mine</title>")
    expect((await setHidden(post({ name: "mine", hidden: true }), "styles")).status).toBe(400)
    expect((await setHidden(post({ name: "mine" }), "styles")).status).toBe(400)

    const templates = builtin(BUNDLED_TEMPLATES_DIR, ".pptx")
    for (const name of templates.slice(0, -1)) {
      expect((await setHidden(post({ name, hidden: true }), "templates")).status).toBe(200)
    }
    const last = await setHidden(post({ name: templates.at(-1), hidden: true }), "templates")
    expect(last.status).toBe(400)
    expect(await last.json()).toEqual({ error: "The last visible one cannot be hidden" })
  })

  it("refuses a cross-site request", async () => {
    const req = new Request("http://127.0.0.1:3000/api/styles/hide", {
      method: "POST", headers: { origin: "https://evil.example" }, body: "{}",
    })
    expect((await setHidden(req, "styles")).status).toBe(403)
  })
})
