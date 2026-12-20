// @vitest-environment node
// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * Outline PUT: writes inside the deck, never through a symlink that leads out of it, and
 * replaces the file whole, so a run_python build reading it never sees half an outline.
 */

import fs from "fs"
import os from "os"
import path from "path"
import { afterAll, beforeAll, describe, expect, it, vi } from "vitest"

type Route = typeof import("./route")

let base: string
let root: string
let outside: string
let savedRoot: string | undefined
let PUT: Route["PUT"]

const put = (id: string) => PUT(new Request(`http://localhost/api/decks/${id}/specs/outline`, {
  method: "PUT",
  headers: { "content-type": "application/json" },
  body: JSON.stringify({ content: "# new" }),
}), { params: Promise.resolve({ id }) })

beforeAll(async () => {
  base = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), "sdpm-outline-")))
  root = path.join(base, "decks")
  outside = path.join(base, "outside")
  fs.mkdirSync(path.join(root, "ok"), { recursive: true })
  fs.mkdirSync(path.join(root, "linkdir"))
  fs.mkdirSync(path.join(root, "linkfile", "specs"), { recursive: true })
  fs.mkdirSync(outside)
  fs.writeFileSync(path.join(outside, "keep.md"), "keep")
  fs.symlinkSync(outside, path.join(root, "linkdir", "specs"))
  fs.symlinkSync(path.join(outside, "keep.md"), path.join(root, "linkfile", "specs", "outline.md"))
  savedRoot = process.env.SDPM_DECK_ROOT
  process.env.SDPM_DECK_ROOT = root
  PUT = (await import("./route")).PUT
})

afterAll(() => {
  if (savedRoot === undefined) delete process.env.SDPM_DECK_ROOT
  else process.env.SDPM_DECK_ROOT = savedRoot
  fs.rmSync(base, { recursive: true, force: true })
})

describe("PUT outline", () => {
  it("writes specs/outline.md in a normal deck", async () => {
    expect((await put("ok")).status).toBe(200)
    expect(fs.readFileSync(path.join(root, "ok", "specs", "outline.md"), "utf-8")).toBe("# new")
  })

  it("refuses a specs directory that is a symlink out of the deck", async () => {
    expect((await put("linkdir")).status).toBe(400)
    expect(fs.existsSync(path.join(outside, "outline.md"))).toBe(false)
  })

  it("does not follow an outline.md symlink out of the deck", async () => {
    expect((await put("linkfile")).status).toBe(400)
    expect(fs.readFileSync(path.join(outside, "keep.md"), "utf-8")).toBe("keep")
  })

  it.skipIf(process.platform === "win32")("keeps the outline's permission bits; a new outline gets the default", async () => {
    const file = path.join(root, "ok", "specs", "outline.md")
    fs.writeFileSync(file, "# old")
    fs.chmodSync(file, 0o600)
    expect((await put("ok")).status).toBe(200)
    expect(fs.readFileSync(file, "utf-8")).toBe("# new")
    expect(fs.statSync(file).mode & 0o777).toBe(0o600)

    fs.mkdirSync(path.join(root, "fresh"))
    const reference = path.join(base, "reference.md")
    fs.writeFileSync(reference, "")
    expect((await put("fresh")).status).toBe(200)
    expect(fs.statSync(path.join(root, "fresh", "specs", "outline.md")).mode & 0o777).toBe(fs.statSync(reference).mode & 0o777)
  })

  it("a reader during the save sees the old outline, never half of the new one", async () => {
    const file = path.join(root, "ok", "specs", "outline.md")
    fs.writeFileSync(file, "- [a] A\n- [b] B\n")
    const realWrite = fs.writeFileSync
    const seen: string[] = []
    // Write half, let a reader look at outline.md, then write the whole text.
    const spy = vi.spyOn(fs, "writeFileSync").mockImplementation(((target: fs.PathOrFileDescriptor, data: string, opts?: fs.WriteFileOptions) => {
      realWrite(target, data.slice(0, data.length / 2), opts)
      seen.push(fs.readFileSync(file, "utf-8"))
      realWrite(target, data, opts)
    }) as typeof fs.writeFileSync)
    try {
      expect((await put("ok")).status).toBe(200)
    } finally {
      spy.mockRestore()
    }
    expect(seen).toEqual(["- [a] A\n- [b] B\n"])
    expect(fs.readFileSync(file, "utf-8")).toBe("# new")
    expect(fs.readdirSync(path.dirname(file))).toEqual(["outline.md"])
  })
})
