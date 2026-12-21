// @vitest-environment node
// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * User style save and rename: a target that is a symlink leading out of the styles directory is
 * refused, and so is a name the organisation uses (409 name_reserved, from a fake library_cli).
 */

import fs from "fs"
import os from "os"
import path from "path"
import { afterAll, beforeAll, beforeEach, describe, expect, it, vi } from "vitest"

import type { LibraryHandler, LibraryRequest } from "@/test/fakeLibraryEngine"

let base: string
let dir: string
let outside: string

const library = vi.hoisted(() => ({ handler: (() => ({ names: [] })) as LibraryHandler, calls: [] as LibraryRequest[] }))
vi.mock("child_process", async () => {
  const { fakeLibrarySpawn } = await import("@/test/fakeLibraryEngine")
  const spawn = fakeLibrarySpawn(library)
  return { spawn, default: { spawn } }
})
vi.mock("@/lib/local/sdpmPaths", () => ({ getUserStylesDir: () => dir, SDPM_ROOT: "/nonexistent" }))

const post = async (name: string) => {
  const { POST } = await import("./route")
  return POST(new Request("http://localhost/api/styles/user", {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({ name, html: "<p>x</p>" }),
  }))
}

const rename = async (name: string, newName: string) => {
  const { PATCH } = await import("./[name]/route")
  return PATCH(new Request(`http://localhost/api/styles/user/${name}`, {
    method: "PATCH",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({ newName }),
  }), { params: Promise.resolve({ name }) })
}

beforeAll(() => {
  base = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), "sdpm-style-")))
  dir = path.join(base, "styles")
  outside = path.join(base, "outside")
  fs.mkdirSync(dir)
  fs.mkdirSync(outside)
  fs.writeFileSync(path.join(outside, "keep.html"), "keep")
  fs.symlinkSync(path.join(outside, "keep.html"), path.join(dir, "linked.html"))
  fs.symlinkSync(path.join(outside, "new.html"), path.join(dir, "dangling.html"))
})

afterAll(() => {
  fs.rmSync(base, { recursive: true, force: true })
})

beforeEach(() => {
  library.calls.length = 0
  library.handler = () => ({ names: ["Corp"] })
})

describe("POST /api/styles/user", () => {
  it("saves a normal style", async () => {
    expect((await post("plain")).status).toBe(200)
    expect(fs.readFileSync(path.join(dir, "plain.html"), "utf-8")).toBe("<p>x</p>")
    expect(library.calls).toEqual([{ op: "reserved", type: "style" }])
  })

  it("does not write through symlinks leading out of the directory", async () => {
    expect((await post("linked")).status).toBe(400)
    expect((await post("dangling")).status).toBe(400)
    expect(fs.readFileSync(path.join(outside, "keep.html"), "utf-8")).toBe("keep")
    expect(fs.existsSync(path.join(outside, "new.html"))).toBe(false)
  })

  it("refuses an organisation name in any case with 409 name_reserved", async () => {
    const res = await post("corp")
    expect(res.status).toBe(409)
    expect(await res.json()).toEqual({ error: "corp is used by your organisation", code: "name_reserved" })
    expect(fs.existsSync(path.join(dir, "corp.html"))).toBe(false)
  })
})

describe("PATCH /api/styles/user/[name]", () => {
  it("renames, but not to an organisation name", async () => {
    fs.writeFileSync(path.join(dir, "old.html"), "<p>old</p>")
    const refused = await rename("old", "CORP")
    expect(refused.status).toBe(409)
    expect((await refused.json()).code).toBe("name_reserved")
    expect(fs.existsSync(path.join(dir, "old.html"))).toBe(true)

    expect((await rename("old", "fresh")).status).toBe(200)
    expect(fs.existsSync(path.join(dir, "fresh.html"))).toBe(true)
  })
})
