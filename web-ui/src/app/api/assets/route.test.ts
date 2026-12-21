// @vitest-environment node
// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * Local asset routes: list, names, search, overview and the multipart register. The engine
 * is a fake `local_cli` child (src/test/fakeAssetEngine.ts).
 */
import fs from "fs"
import path from "path"
import { beforeEach, describe, expect, it, vi } from "vitest"

import { ENGINE_CRASH, type EngineHandler, type EngineRequest } from "@/test/fakeAssetEngine"

const engine = vi.hoisted(() => ({ handler: (() => ({})) as EngineHandler, calls: [] as EngineRequest[] }))
vi.mock("child_process", async () => {
  const { fakeSpawn } = await import("@/test/fakeAssetEngine")
  const spawn = fakeSpawn(engine)
  return { spawn, default: { spawn } }
})
vi.mock("@/lib/local/sdpmPaths", () => ({ SDPM_ROOT: "/nonexistent", getState: () => ({}), updateState: vi.fn() }))

import { GET, POST } from "./route"
import { GET as names } from "./names/route"
import { GET as search } from "./search/route"
import { GET as tags } from "./tags/route"
import { GET as overview } from "./sources/route"

const ID_A = "a".repeat(32)
const ID_B = "b".repeat(32)
const BASE = "http://127.0.0.1:3000/api/assets"

function registerRequest(meta: unknown, files: Record<string, Blob>, headers: Record<string, string> = {}): Request {
  const form = new FormData()
  form.append("meta", JSON.stringify(meta))
  for (const [key, blob] of Object.entries(files)) form.append(key, blob, "source.svg")
  return new Request(BASE, { method: "POST", body: form, headers })
}

const svg = () => new Blob(["<svg xmlns='http://www.w3.org/2000/svg'/>"])

beforeEach(() => {
  engine.calls.length = 0
  engine.handler = () => ({})
  vi.spyOn(console, "error").mockImplementation(() => {})
})

describe("GET /api/assets", () => {
  it("passes source, kind and paging to the engine", async () => {
    engine.handler = () => ({ assets: [], total: 0 })
    const res = await GET(new Request(`${BASE}?source=my-co&kind=external&offset=5&limit=10`))
    expect(res.status).toBe(200)
    expect(await res.json()).toEqual({ assets: [], total: 0 })
    expect(engine.calls[0]).toEqual({ op: "list", source: "my-co", kind: "external", offset: 5, limit: 10 })
  })

  it("accepts kind org (an organisation pack's source)", async () => {
    engine.handler = () => ({ assets: [], total: 0 })
    const res = await GET(new Request(`${BASE}?source=corp&kind=org`))
    expect(res.status).toBe(200)
    expect(engine.calls[0]).toEqual({ op: "list", source: "corp", kind: "org", offset: 0, limit: 100 })
  })

  it.each([
    "?kind=user",
    "?source=my-co&kind=other",
    "?source=my-co&limit=0",
    "?source=my-co&limit=201",
    "?source=my-co&offset=-1",
    "?source=my-co&offset=x",
    `?source=${"s".repeat(201)}`,
  ])("refuses %s with 400 before the engine runs", async (query) => {
    const res = await GET(new Request(`${BASE}${query}`))
    expect(res.status).toBe(400)
    expect(await res.json()).toMatchObject({ error: "invalid_request" })
    expect(engine.calls).toHaveLength(0)
  })

  it("answers 404 for a source the engine does not know", async () => {
    engine.handler = () => ({ error: { code: "not_found", message: "no" } })
    const res = await GET(new Request(`${BASE}?source=nope`))
    expect(res.status).toBe(404)
    expect(await res.json()).toEqual({ error: "not_found", message: "no" })
  })

  it("answers 500 when the engine fails", async () => {
    engine.handler = () => ENGINE_CRASH
    const res = await GET(new Request(`${BASE}?source=my-co`))
    expect(res.status).toBe(500)
    expect(await res.json()).toEqual({ error: "storage_error" })
  })
})

describe("names, search and overview", () => {
  it("names needs a source", async () => {
    expect((await names(new Request(`${BASE}/names`))).status).toBe(400)
    engine.handler = () => ({ names: ["logo"] })
    const res = await names(new Request(`${BASE}/names?source=my-co`))
    expect(await res.json()).toEqual({ names: ["logo"] })
    expect(engine.calls[0]).toEqual({ op: "names", source: "my-co" })
  })

  it("tags needs a source", async () => {
    expect((await tags(new Request(`${BASE}/tags`))).status).toBe(400)
    engine.handler = () => ({ tags: [{ tag: "brand", count: 2, lastUsed: "" }] })
    const res = await tags(new Request(`${BASE}/tags?source=my-co`))
    expect(await res.json()).toEqual({ tags: [{ tag: "brand", count: 2, lastUsed: "" }] })
    expect(engine.calls[0]).toEqual({ op: "tags", source: "my-co" })
  })

  it("search checks q and limit", async () => {
    expect((await search(new Request(`${BASE}/search?limit=51`))).status).toBe(400)
    expect((await search(new Request(`${BASE}/search?q=${"q".repeat(201)}`))).status).toBe(400)
    engine.handler = () => ({ query: "", sources: [] })
    const res = await search(new Request(`${BASE}/search?q=logo`))
    expect(res.status).toBe(200)
    expect(engine.calls[0]).toEqual({ op: "search", q: "logo", limit: 20 })
  })

  it("overview answers the engine's overview", async () => {
    engine.handler = () => ({ sources: [], rules: {}, catalog_installed: false })
    const res = await overview()
    expect(await res.json()).toEqual({ sources: [], rules: {}, catalog_installed: false })
  })
})

describe("POST /api/assets (multipart register)", () => {
  const meta = {
    source: "my-co",
    items: [
      { uploadId: ID_A, ext: ".svg", key: "asset-1", aliases: ["ロゴ最終版"], tags: ["brand"], description: "" },
      { uploadId: ID_B, ext: ".svg", key: "mark", tags: [], description: "d" },
    ],
  }

  it("refuses a cross-site request before reading the body", async () => {
    const res = await POST(registerRequest(meta, { [`file-${ID_A}`]: svg(), [`file-${ID_B}`]: svg() }, {
      origin: "https://evil.example", host: "127.0.0.1:3000",
    }))
    expect(res.status).toBe(403)
    expect(engine.calls).toHaveLength(0)
  })

  it("writes each file to a private temp dir, adds index to the results and removes the dir", async () => {
    let seen: { paths: string[]; contents: string[] } | null = null
    engine.handler = (request) => {
      const items = request.items as { path: string }[]
      seen = { paths: items.map((i) => i.path), contents: items.map((i) => fs.readFileSync(i.path, "utf-8")) }
      return { results: [{ status: "available", asset: { label: "ロゴ最終版" } }, { status: "rejected", code: "name_taken", message: "m" }] }
    }
    const res = await POST(registerRequest(meta, { [`file-${ID_A}`]: svg(), [`file-${ID_B}`]: new Blob(["two"]) }))
    expect(res.status).toBe(200)
    expect(await res.json()).toEqual({
      results: [
        { index: 0, status: "available", asset: { label: "ロゴ最終版" } },
        { index: 1, status: "rejected", code: "name_taken", message: "m" },
      ],
    })
    const call = engine.calls[0]
    expect(call.op).toBe("register")
    expect(call.source).toBe("my-co")
    expect((call.items as Record<string, unknown>[]).map(({ path: _p, ...rest }) => rest)).toEqual(meta.items)
    expect(seen!.contents[1]).toBe("two")
    const dir = path.dirname(seen!.paths[0])
    expect(path.basename(dir)).toMatch(/^sdpm-assets-/)
    // No request input in the temp file names.
    expect(seen!.paths.map((p) => path.basename(p))).toEqual(["0.upload", "1.upload"])
    expect(fs.existsSync(dir)).toBe(false)
  })

  it("removes the temp dir when the engine fails", async () => {
    let dir = ""
    engine.handler = (request) => {
      dir = path.dirname((request.items as { path: string }[])[0].path)
      expect(fs.existsSync(dir)).toBe(true)
      return ENGINE_CRASH
    }
    const res = await POST(registerRequest(meta, { [`file-${ID_A}`]: svg(), [`file-${ID_B}`]: svg() }))
    expect(res.status).toBe(500)
    expect(dir).not.toBe("")
    expect(fs.existsSync(dir)).toBe(false)
  })

  it.each([
    ["read_only", 403],
    ["source_reserved", 400],
    ["source_invalid", 400],
    ["source_taken", 400],
    ["invalid_request", 400],
  ])("maps the batch rejection %s to %i", async (code, status) => {
    engine.handler = () => ({ error: { code, message: "m" } })
    const res = await POST(registerRequest(meta, { [`file-${ID_A}`]: svg(), [`file-${ID_B}`]: svg() }))
    expect(res.status).toBe(status)
    expect(await res.json()).toEqual({ error: code, message: "m" })
  })

  it.each([
    ["no items", { source: "my-co", items: [] }],
    ["21 items", { source: "my-co", items: Array.from({ length: 21 }, (_, i) => ({ uploadId: i.toString(16).padStart(32, "0") })) }],
    ["a bad uploadId", { source: "my-co", items: [{ uploadId: "../x", ext: ".svg" }] }],
  ])("refuses %s with 400", async (_label, body) => {
    const res = await POST(registerRequest(body, {}))
    expect(res.status).toBe(400)
    expect(engine.calls).toHaveLength(0)
  })

  it("refuses an item without its file part", async () => {
    const res = await POST(registerRequest(meta, { [`file-${ID_A}`]: svg() }))
    expect(res.status).toBe(400)
    expect(engine.calls).toHaveLength(0)
  })
})
