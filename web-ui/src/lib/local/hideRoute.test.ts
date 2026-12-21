// @vitest-environment node
// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * The local hide routes ask `sdpm.library_cli` `hide` (a fake process here) and write the
 * answered names to state.json `hidden_builtins`, which the local MCP server reads.
 */
import fs from "fs"
import os from "os"
import path from "path"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"

import { LIBRARY_CRASH, type LibraryHandler, type LibraryRequest } from "@/test/fakeLibraryEngine"

const library = vi.hoisted(() => ({ handler: (() => ({})) as LibraryHandler, calls: [] as LibraryRequest[] }))
vi.mock("child_process", async () => {
  const { fakeLibrarySpawn } = await import("@/test/fakeLibraryEngine")
  const spawn = fakeLibrarySpawn(library)
  return { spawn, default: { spawn } }
})

import { setHidden } from "./hideRoute"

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
    library.calls.length = 0
    library.handler = () => ({ hidden: [] })
  })

  afterEach(() => {
    vi.unstubAllEnvs()
    vi.restoreAllMocks()
    fs.rmSync(tmp, { recursive: true, force: true })
  })

  it("stores the names the library answers, keeping the other kind", async () => {
    fs.mkdirSync(path.join(tmp, "sdpm"), { recursive: true })
    fs.writeFileSync(path.join(tmp, "sdpm", "state.json"), JSON.stringify({ hidden_builtins: { templates: ["x"] } }))
    library.handler = () => ({ hidden: ["corp"] })
    const res = await setHidden(post({ name: "corp", hidden: true }), "styles")
    expect(await res.json()).toEqual({ ok: true, hidden: ["corp"] })
    expect(library.calls).toEqual([{ op: "hide", type: "style", name: "corp", hidden: true }])
    expect(state().hidden_builtins).toEqual({ templates: ["x"], styles: ["corp"] })

    library.handler = () => ({ hidden: [] })
    await setHidden(post({ name: "corp", hidden: false }), "templates")
    expect(library.calls[1]).toEqual({ op: "hide", type: "template", name: "corp", hidden: false })
    expect(state().hidden_builtins).toEqual({ templates: [], styles: ["corp"] })
  })

  it("answers a refusal with 400 and its message, writing nothing", async () => {
    library.handler = () => ({ error: { code: "hide_refused", message: "The last visible one cannot be hidden" } })
    const res = await setHidden(post({ name: "last", hidden: true }), "templates")
    expect(res.status).toBe(400)
    expect(await res.json()).toEqual({ error: "The last visible one cannot be hidden" })
    expect(fs.existsSync(path.join(tmp, "sdpm", "state.json"))).toBe(false)
  })

  it("refuses a malformed body without asking the library", async () => {
    expect((await setHidden(post({ name: "mine" }), "styles")).status).toBe(400)
    expect((await setHidden(post({ hidden: true }), "styles")).status).toBe(400)
    expect(library.calls).toEqual([])
  })

  it("answers 500 when the library fails", async () => {
    vi.spyOn(console, "error").mockImplementation(() => {})
    library.handler = () => LIBRARY_CRASH
    const res = await setHidden(post({ name: "a", hidden: true }), "styles")
    expect(res.status).toBe(500)
    expect(await res.json()).toEqual({ error: "The library could not be read; retry." })
  })

  it("refuses a cross-site request", async () => {
    const req = new Request("http://127.0.0.1:3000/api/styles/hide", {
      method: "POST", headers: { origin: "https://evil.example" }, body: "{}",
    })
    expect((await setHidden(req, "styles")).status).toBe(403)
    expect(library.calls).toEqual([])
  })
})
