// @vitest-environment node
// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * Local organisation pack route: only a same-site `application/zip` body of at most 200 MB
 * reaches `sdpm.library_cli` (a fake process here), refusals keep their code, reasons and the
 * design's status, and the temp copy of the zip is always removed.
 */
import fs from "fs"
import { beforeEach, describe, expect, it, vi } from "vitest"

import { LIBRARY_CRASH, type LibraryHandler, type LibraryRequest } from "@/test/fakeLibraryEngine"

const library = vi.hoisted(() => ({ handler: (() => ({})) as LibraryHandler, calls: [] as LibraryRequest[] }))
vi.mock("child_process", async () => {
  const { fakeLibrarySpawn } = await import("@/test/fakeLibraryEngine")
  const spawn = fakeLibrarySpawn(library)
  return { spawn, default: { spawn } }
})
vi.mock("@/lib/local/sdpmPaths", () => ({ SDPM_ROOT: "/nonexistent" }))

import { DELETE, GET, POST } from "./route"

const BASE = "http://127.0.0.1:3000/api/org-pack"
const MiB = 1024 * 1024

function postZip(body: BodyInit, headers: Record<string, string> = {}): Request {
  return new Request(BASE, {
    method: "POST",
    headers: { origin: "http://127.0.0.1:3000", "content-type": "application/zip", ...headers },
    body,
    duplex: "half",
  } as RequestInit)
}

beforeEach(() => {
  library.calls.length = 0
  library.handler = () => ({})
  vi.restoreAllMocks()
  vi.spyOn(console, "error").mockImplementation(() => {})
})

describe("GET /api/org-pack", () => {
  it("answers org_view", async () => {
    const view = { pack: { name: "corp", version: "1.0.0", description: "" }, defaults: { style: "corp", template: null, theme: "corp-blue" }, themes: { hidden: ["ink"], items: [] }, local: { mode: "installed", location: "/x", installedAt: "t", problems: [], notices: [] } }
    library.handler = () => view
    const res = await GET()
    expect(res.status).toBe(200)
    expect(await res.json()).toEqual(view)
    expect(library.calls).toEqual([{ op: "org_view" }])
  })

  it("answers 500 when the library fails", async () => {
    library.handler = () => LIBRARY_CRASH
    const res = await GET()
    expect(res.status).toBe(500)
    expect(await res.json()).toEqual({ error: "The library could not be read; retry." })
  })
})

describe("POST /api/org-pack", () => {
  it("installs the zip from a temp copy and removes the copy", async () => {
    let seen: { path: string; body: string } | null = null
    library.handler = (request) => {
      const file = request.path as string
      seen = { path: file, body: fs.readFileSync(file, "utf-8") }
      return { pack: { name: "corp", version: "1.0.0" }, same: false, counts: { styles: 1 }, notices: [] }
    }
    const res = await POST(postZip("PK-zip-bytes"))
    expect(res.status).toBe(200)
    expect(await res.json()).toEqual({ pack: { name: "corp", version: "1.0.0" }, same: false, counts: { styles: 1 }, notices: [] })
    expect(library.calls.map(c => c.op)).toEqual(["org_install"])
    expect(seen!.body).toBe("PK-zip-bytes")
    expect(seen!.path).toMatch(/sdpm-org-[^/\\]+[/\\]pack\.zip$/)
    expect(fs.existsSync(seen!.path)).toBe(false)
  })

  it("refuses a cross-site request with 403", async () => {
    const res = await POST(postZip("PK", { origin: "https://evil.example" }))
    expect(res.status).toBe(403)
    expect(library.calls).toEqual([])
  })

  it.each(["multipart/form-data; boundary=x", "text/plain", ""])("refuses Content-Type %j with 415", async (type) => {
    const res = await POST(postZip("PK", { "content-type": type }))
    expect(res.status).toBe(415)
    expect(library.calls).toEqual([])
  })

  it("refuses a declared body over 200 MB with 413 without reading it", async () => {
    const res = await POST(postZip("PK", { "content-length": String(200 * MiB + 1) }))
    expect(res.status).toBe(413)
    expect(library.calls).toEqual([])
  })

  it("stops reading a streamed body once it passes 200 MB (413)", async () => {
    vi.spyOn(fs, "writeSync").mockImplementation(() => 0)
    const chunk = new Uint8Array(MiB)
    let sent = 0
    const body = new ReadableStream<Uint8Array>({
      pull(controller) {
        sent += 1
        if (sent > 300) controller.close()
        else controller.enqueue(chunk)
      },
    })
    const res = await POST(postZip(body))
    expect(res.status).toBe(413)
    expect(sent).toBeLessThan(210)
    expect(library.calls).toEqual([])
  })

  it.each([
    ["not_a_zip", 400],
    ["archive_unsafe", 400],
    ["invalid_request", 400],
    ["managed_elsewhere", 409],
    ["busy", 409],
    ["storage_error", 500],
  ])("answers the refusal %s with %i", async (code, status) => {
    library.handler = () => ({ error: { code, message: `${code} message` } })
    const res = await POST(postZip("PK"))
    expect(res.status).toBe(status)
    expect(await res.json()).toEqual({ error: { code, message: `${code} message` } })
  })

  it("answers pack_invalid with 400 and its reasons", async () => {
    library.handler = () => ({ error: { code: "pack_invalid", message: "pack.zip: 2 problems", reasons: ["a", "b"] } })
    const res = await POST(postZip("PK"))
    expect(res.status).toBe(400)
    expect(await res.json()).toEqual({ error: { code: "pack_invalid", message: "pack.zip: 2 problems", reasons: ["a", "b"] } })
  })

  it("answers 500 when the library fails, and still removes the copy", async () => {
    let file = ""
    library.handler = (request) => { file = request.path as string; return LIBRARY_CRASH }
    const res = await POST(postZip("PK"))
    expect(res.status).toBe(500)
    expect(await res.json()).toEqual({ error: "The library could not be read; retry." })
    expect(file).not.toBe("")
    expect(fs.existsSync(file)).toBe(false)
  })
})

describe("DELETE /api/org-pack", () => {
  const del = (origin = "http://127.0.0.1:3000") => DELETE(new Request(BASE, { method: "DELETE", headers: { origin } }))

  it("removes the pack", async () => {
    library.handler = () => ({ removed: true })
    const res = await del()
    expect(res.status).toBe(200)
    expect(await res.json()).toEqual({ removed: true })
    expect(library.calls).toEqual([{ op: "org_remove" }])
  })

  it("answers not_installed with 404", async () => {
    library.handler = () => ({ error: { code: "not_installed", message: "No organisation pack is installed" } })
    const res = await del()
    expect(res.status).toBe(404)
    expect((await res.json()).error.code).toBe("not_installed")
  })

  it("refuses a cross-site request with 403", async () => {
    expect((await del("https://evil.example")).status).toBe(403)
    expect(library.calls).toEqual([])
  })
})
