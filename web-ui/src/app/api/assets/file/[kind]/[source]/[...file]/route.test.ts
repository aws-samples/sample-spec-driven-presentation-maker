// @vitest-environment node
// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * Local asset file route: the directory comes only from the engine's `source_dirs` by an exact
 * `${kind}/${source}` match, the file stays inside it, and every answer carries the headers that
 * keep it from running as a document or being probed from another origin.
 */
import fs from "fs"
import os from "os"
import path from "path"
import { afterAll, beforeAll, beforeEach, describe, expect, it, vi } from "vitest"

import type { EngineHandler, EngineRequest } from "@/test/fakeAssetEngine"

const engine = vi.hoisted(() => ({ handler: (() => ({})) as EngineHandler, calls: [] as EngineRequest[] }))
vi.mock("child_process", async () => {
  const { fakeSpawn } = await import("@/test/fakeAssetEngine")
  const spawn = fakeSpawn(engine)
  return { spawn, default: { spawn } }
})
vi.mock("@/lib/local/sdpmPaths", () => ({ SDPM_ROOT: "/nonexistent", getState: () => ({}), updateState: vi.fn() }))

import { resetAssetEngineCache } from "@/lib/local/assetEngine"
import { GET } from "./route"

let base: string
let userDir: string
let handPlaced: string

const get = (kind: string, source: string, file: string[]) =>
  GET(new Request(`http://127.0.0.1:3000/api/assets/file/${kind}/${source}/${file.join("/")}`),
    { params: Promise.resolve({ kind, source, file }) })

beforeAll(() => {
  base = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), "sdpm-asset-file-")))
  userDir = path.join(base, "assets", "my-co")
  // A hand-placed source whose manifest names a source unlike its directory.
  handPlaced = path.join(base, "elsewhere", "folder-name")
  fs.mkdirSync(path.join(userDir, "sub"), { recursive: true })
  fs.mkdirSync(handPlaced, { recursive: true })
  fs.mkdirSync(path.join(userDir, "folder.svg"))
  fs.writeFileSync(path.join(userDir, "logo.svg"), "<svg xmlns='http://www.w3.org/2000/svg'/>")
  fs.writeFileSync(path.join(userDir, "sub", "mark.PNG"), "png")
  fs.writeFileSync(path.join(userDir, "notes.txt"), "text")
  fs.writeFileSync(path.join(handPlaced, "icon.jpg"), "jpg")
  fs.writeFileSync(path.join(base, "secret.svg"), "secret")
  fs.symlinkSync(path.join(base, "secret.svg"), path.join(userDir, "linked.svg"))
})

afterAll(() => {
  fs.rmSync(base, { recursive: true, force: true })
})

beforeEach(() => {
  resetAssetEngineCache()
  engine.calls.length = 0
  engine.handler = () => ({ "user/my-co": userDir, "external/My_Brand": handPlaced, "org/corp": handPlaced })
})

describe("GET /api/assets/file/[kind]/[source]/[...file]", () => {
  it("serves a file with the safety headers", async () => {
    const res = await get("user", "my-co", ["logo.svg"])
    expect(res.status).toBe(200)
    expect(await res.text()).toContain("<svg")
    expect(res.headers.get("content-type")).toBe("image/svg+xml")
    expect(res.headers.get("x-content-type-options")).toBe("nosniff")
    expect(res.headers.get("content-security-policy")).toBe("default-src 'none'; img-src data:; style-src 'unsafe-inline'; sandbox")
    expect(res.headers.get("content-disposition")).toBe("attachment")
    expect(res.headers.get("cache-control")).toBe("private, max-age=60")
    expect(res.headers.get("cross-origin-resource-policy")).toBe("same-origin")
  })

  it("looks the directory up by exact kind/source, not by building a path from the source", async () => {
    const res = await get("external", "My_Brand", ["icon.jpg"])
    expect(res.status).toBe(200)
    expect(res.headers.get("content-type")).toBe("image/jpeg")
    // The same source under another kind, or another spelling, is not found.
    expect((await get("user", "My_Brand", ["icon.jpg"])).status).toBe(404)
    expect((await get("external", "my_brand", ["icon.jpg"])).status).toBe(404)
    expect((await get("external", "folder-name", ["icon.jpg"])).status).toBe(404)
    expect((await get("user", "__proto__", ["logo.svg"])).status).toBe(404)
  })

  it("serves an organisation source's file (kind org)", async () => {
    const res = await get("org", "corp", ["icon.jpg"])
    expect(res.status).toBe(200)
    expect(res.headers.get("content-type")).toBe("image/jpeg")
    expect((await get("builtin", "corp", ["icon.jpg"])).status).toBe(404)
  })

  it("serves files in sub folders, extension case-insensitive", async () => {
    const res = await get("user", "my-co", ["sub", "mark.PNG"])
    expect(res.status).toBe(200)
    expect(res.headers.get("content-type")).toBe("image/png")
  })

  it("caches source_dirs", async () => {
    await get("user", "my-co", ["logo.svg"])
    await get("user", "my-co", ["logo.svg"])
    expect(engine.calls.filter((c) => c.op === "source_dirs")).toHaveLength(1)
  })

  it.each([
    ["a bad kind", "other", "my-co", ["logo.svg"]],
    ["a dot-dot segment", "user", "my-co", ["..", "..", "secret.svg"]],
    ["an empty segment", "user", "my-co", ["", "logo.svg"]],
    ["a slash inside a segment", "user", "my-co", ["../secret.svg"]],
    ["another extension", "user", "my-co", ["notes.txt"]],
    ["a symlink out of the directory", "user", "my-co", ["linked.svg"]],
    ["a missing file", "user", "my-co", ["missing.svg"]],
    ["a directory", "user", "my-co", ["folder.svg"]],
    ["an unknown source", "user", "other", ["logo.svg"]],
  ])("answers 404 for %s", async (_label, kind, source, file) => {
    const res = await get(kind, source, file)
    expect(res.status).toBe(404)
    expect(await res.text()).not.toContain("secret")
  })
})
