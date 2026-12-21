// @vitest-environment node
// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * Local style list and detail: the rows and the file locations come from `sdpm.library_cli`
 * (a fake process here); the routes pass the rows through and read only the file it names.
 */
import fs from "fs"
import os from "os"
import path from "path"
import { afterAll, beforeAll, beforeEach, describe, expect, it, vi } from "vitest"

import { LIBRARY_CRASH, type LibraryHandler, type LibraryRequest } from "@/test/fakeLibraryEngine"

const library = vi.hoisted(() => ({ handler: (() => ({})) as LibraryHandler, calls: [] as LibraryRequest[] }))
vi.mock("child_process", async () => {
  const { fakeLibrarySpawn } = await import("@/test/fakeLibraryEngine")
  const spawn = fakeLibrarySpawn(library)
  return { spawn, default: { spawn } }
})
vi.mock("@/lib/local/sdpmPaths", () => ({ SDPM_ROOT: "/nonexistent" }))

import { resetStyleIconsCache } from "@/lib/local/styleIcons"
import { GET as list } from "./route"
import { GET as detail } from "./[name]/route"

let base: string
let orgDir: string

const get = (name: string) =>
  detail(new Request(`http://127.0.0.1:3000/api/styles/${name}`), { params: Promise.resolve({ name }) })

beforeAll(() => {
  base = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), "sdpm-styles-route-")))
  orgDir = path.join(base, "org", "styles")
  fs.mkdirSync(orgDir, { recursive: true })
  fs.writeFileSync(path.join(orgDir, "corp.html"), "<title>Corp</title>")
  fs.writeFileSync(path.join(base, "secret.html"), "secret")
  fs.symlinkSync(path.join(base, "secret.html"), path.join(orgDir, "linked.html"))
})

afterAll(() => {
  fs.rmSync(base, { recursive: true, force: true })
})

beforeEach(() => {
  library.calls.length = 0
  library.handler = () => ({})
  resetStyleIconsCache()
  vi.spyOn(console, "error").mockImplementation(() => {})
  vi.spyOn(console, "warn").mockImplementation(() => {})
})

describe("GET /api/styles", () => {
  it("answers the library's rows, default and shadows included", async () => {
    const rows = [
      { name: "corp", description: "Corp", html: "<title>Corp</title>", kind: "org", hidden: false, default: true, shadows: ["builtin"] },
      { name: "mine", description: "", html: "<p/>", kind: "user", hidden: false },
      { name: "plain", description: "", html: "<svg><use href='#x'/></svg>", kind: "builtin", hidden: true },
    ]
    library.handler = () => ({ styles: rows })
    const res = await list()
    expect(res.status).toBe(200)
    // The icon inliner is not the library: it fails here, so the stored HTML is shown.
    expect(await res.json()).toEqual({ styles: rows })
    expect(library.calls).toEqual([{ op: "styles" }])
  })

  it("answers 500 when the library fails", async () => {
    library.handler = () => LIBRARY_CRASH
    const res = await list()
    expect(res.status).toBe(500)
    expect(await res.json()).toEqual({ error: "The library could not be read; retry." })
  })
})

describe("GET /api/styles/[name]", () => {
  it("reads the file locate names (an organisation style)", async () => {
    library.handler = () => ({ kind: "org", path: path.join(orgDir, "corp.html") })
    const res = await get("corp")
    expect(res.status).toBe(200)
    expect(await res.json()).toEqual({ fullHtml: "<title>Corp</title>", html: "<title>Corp</title>" })
    expect(library.calls).toEqual([{ op: "locate", type: "style", name: "corp" }])
  })

  it("answers 404 when locate finds nothing or names a file leading out of its directory", async () => {
    library.handler = () => null
    expect((await get("missing")).status).toBe(404)
    library.handler = () => ({ kind: "org", path: path.join(orgDir, "linked.html") })
    expect((await get("linked")).status).toBe(404)
  })

  it("refuses a malformed name without asking the library", async () => {
    expect((await get("../x")).status).toBe(400)
    expect(library.calls).toEqual([])
  })

  it("answers 500 when the library fails", async () => {
    library.handler = () => LIBRARY_CRASH
    expect((await get("corp")).status).toBe(500)
  })
})
