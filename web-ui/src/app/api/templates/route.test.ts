// @vitest-environment node
// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * Local template routes over `sdpm.library_cli` (a fake process here): the list stores the
 * analysis updates in state.json and leaves them out of the answer, the download and the note
 * go by `locate`, and an own template cannot take an organisation name.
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
  // The upload route's own analysis: fails here, so it stores the minimal metadata.
  const execFileSync = () => { throw new Error("no analysis in tests") }
  return { spawn, execFileSync, default: { spawn, execFileSync } }
})

import { GET as list } from "./route"
import { GET as download } from "./[name]/route"
import { PATCH as note } from "./builtin/[name]/route"
import { POST as upload } from "./user/route"
import { PATCH as renameUser } from "./user/[name]/route"

let tmp: string
const configDir = () => path.join(tmp, "sdpm")
const state = () => JSON.parse(fs.readFileSync(path.join(configDir(), "state.json"), "utf-8"))
const writeState = (value: unknown) => {
  fs.mkdirSync(configDir(), { recursive: true })
  fs.writeFileSync(path.join(configDir(), "state.json"), JSON.stringify(value))
}
const params = (name: string) => ({ params: Promise.resolve({ name }) })
const json = (method: string, url: string, body: unknown) =>
  new Request(url, { method, headers: { "content-type": "application/json" }, body: JSON.stringify(body) })

beforeEach(() => {
  tmp = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), "sdpm-templates-route-")))
  vi.stubEnv("XDG_CONFIG_HOME", tmp)
  vi.stubEnv("APPDATA", tmp)
  library.calls.length = 0
  library.handler = () => ({})
  vi.spyOn(console, "error").mockImplementation(() => {})
})

afterEach(() => {
  vi.unstubAllEnvs()
  vi.restoreAllMocks()
  fs.rmSync(tmp, { recursive: true, force: true })
})

describe("GET /api/templates", () => {
  it("stores metadata_updates over the current cache and answers only the rows", async () => {
    writeState({ template_metadata: { mine: { theme_colors: { a: 1 } }, "builtin:old": { fonts: {} } }, other: 1 })
    const rows = [
      { name: "corp", kind: "org", default: true, description: "", theme_colors: { b: 2 } },
      { name: "mine", kind: "user", description: "", theme_colors: { a: 1 } },
    ]
    library.handler = () => ({
      templates: rows,
      metadata_updates: { "org:corp": { theme_colors: { b: 2 }, fonts: {}, layout_count: 3, stamp: "1:2" } },
    })
    const res = await list()
    expect(res.status).toBe(200)
    expect(await res.json()).toEqual({ templates: rows })
    expect(library.calls).toEqual([{ op: "templates" }])
    expect(state()).toEqual({
      other: 1,
      template_metadata: {
        mine: { theme_colors: { a: 1 } },
        "builtin:old": { fonts: {} },
        "org:corp": { theme_colors: { b: 2 }, fonts: {}, layout_count: 3, stamp: "1:2" },
      },
    })
  })

  it("writes nothing when nothing was analysed", async () => {
    library.handler = () => ({ templates: [], metadata_updates: {} })
    expect((await list()).status).toBe(200)
    expect(fs.existsSync(path.join(configDir(), "state.json"))).toBe(false)
  })

  it("answers 500 when the library fails", async () => {
    library.handler = () => LIBRARY_CRASH
    const res = await list()
    expect(res.status).toBe(500)
    expect(await res.json()).toEqual({ error: "The library could not be read; retry." })
  })
})

describe("GET /api/templates/[name]", () => {
  it("serves the file locate names", async () => {
    const dir = path.join(tmp, "org", "templates")
    fs.mkdirSync(dir, { recursive: true })
    fs.writeFileSync(path.join(dir, "corp.pptx"), "pptx")
    library.handler = () => ({ kind: "org", path: path.join(dir, "corp.pptx") })
    const res = await download(new Request("http://127.0.0.1:3000/api/templates/corp"), params("corp"))
    expect(res.status).toBe(200)
    expect(await res.text()).toBe("pptx")
    expect(res.headers.get("content-disposition")).toBe('attachment; filename="corp.pptx"')
    expect(library.calls).toEqual([{ op: "locate", type: "template", name: "corp.pptx" }])
  })

  it("answers 404 when locate finds nothing, 500 when the library fails", async () => {
    library.handler = () => null
    expect((await download(new Request("http://127.0.0.1:3000/api/templates/x"), params("x"))).status).toBe(404)
    library.handler = () => LIBRARY_CRASH
    expect((await download(new Request("http://127.0.0.1:3000/api/templates/x"), params("x"))).status).toBe(500)
  })
})

describe("PATCH /api/templates/builtin/[name]", () => {
  const patch = (name: string) => note(json("PATCH", `http://127.0.0.1:3000/api/templates/builtin/${name}`, { description: " Our deck " }), params(name))

  it("stores a note on an organisation or built-in template", async () => {
    library.handler = () => ({ kind: "org", path: "/p/corp.pptx" })
    const res = await patch("corp")
    expect(res.status).toBe(200)
    expect(await res.json()).toEqual({ updated: "corp", description: "Our deck" })
    expect(state().builtin_template_notes).toEqual({ corp: "Our deck" })
    expect(library.calls).toEqual([{ op: "locate", type: "template", name: "corp" }])

    library.handler = () => ({ kind: "builtin", path: "/p/plain.pptx" })
    expect((await patch("plain")).status).toBe(200)
  })

  it("answers 404 for an own or unknown template", async () => {
    library.handler = () => ({ kind: "user", path: "/p/mine.pptx" })
    expect((await patch("mine")).status).toBe(404)
    library.handler = () => null
    expect((await patch("zz")).status).toBe(404)
    expect(fs.existsSync(path.join(configDir(), "state.json"))).toBe(false)
  })
})

describe("own templates cannot take an organisation name", () => {
  beforeEach(() => {
    library.handler = () => ({ names: ["Corp"] })
  })

  it("POST /api/templates/user refuses with 409 name_reserved", async () => {
    const form = new FormData()
    form.append("file", new Blob(["pptx"]), "corp.pptx")
    const res = await upload(new Request("http://127.0.0.1:3000/api/templates/user", { method: "POST", body: form }))
    expect(res.status).toBe(409)
    expect(await res.json()).toEqual({ error: "corp is used by your organisation", code: "name_reserved" })
    expect(library.calls).toEqual([{ op: "reserved", type: "template" }])
    expect(fs.existsSync(path.join(configDir(), "templates", "corp.pptx"))).toBe(false)
  })

  it("POST /api/templates/user saves another name", async () => {
    const form = new FormData()
    form.append("file", new Blob(["pptx"]), "mine.pptx")
    const res = await upload(new Request("http://127.0.0.1:3000/api/templates/user", { method: "POST", body: form }))
    expect(res.status).toBe(200)
    expect(fs.readFileSync(path.join(configDir(), "templates", "mine.pptx"), "utf-8")).toBe("pptx")
  })

  it("PATCH /api/templates/user/[name] refuses a rename to an organisation name", async () => {
    fs.mkdirSync(path.join(configDir(), "templates"), { recursive: true })
    fs.writeFileSync(path.join(configDir(), "templates", "old.pptx"), "pptx")
    const res = await renameUser(json("PATCH", "http://127.0.0.1:3000/api/templates/user/old", { newName: "CORP" }), params("old"))
    expect(res.status).toBe(409)
    expect((await res.json()).code).toBe("name_reserved")
    expect(fs.existsSync(path.join(configDir(), "templates", "old.pptx"))).toBe(true)

    const ok = await renameUser(json("PATCH", "http://127.0.0.1:3000/api/templates/user/old", { newName: "fresh" }), params("old"))
    expect(ok.status).toBe(200)
  })

  it("answers 500 when the reserved names cannot be read", async () => {
    library.handler = () => LIBRARY_CRASH
    const form = new FormData()
    form.append("file", new Blob(["pptx"]), "mine.pptx")
    expect((await upload(new Request("http://127.0.0.1:3000/api/templates/user", { method: "POST", body: form }))).status).toBe(500)
  })
})
