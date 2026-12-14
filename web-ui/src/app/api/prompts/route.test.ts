// @vitest-environment node
// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * The local prompt preset routes: one `{id}.json` per preset, the same shapes and status
 * codes as the cloud `/prompts` routes, the id checked before it becomes a path, and the
 * symlink containment the other local stores have.
 */

import fs from "fs"
import os from "os"
import path from "path"
import { afterAll, beforeAll, beforeEach, describe, expect, it, vi } from "vitest"

let base: string
let dir: string
let outside: string

vi.mock("@/lib/local/sdpmPaths", () => ({ getUserPromptsDir: () => dir }))

const MISSING = "c".repeat(32)
const PRESET = { title: " Board update ", description: "For the board", body: "Five slides." }

const json = (method: string, body: unknown) => new Request("http://localhost/api/prompts", {
  method,
  headers: { "content-type": "application/json" },
  body: JSON.stringify(body),
})

const list = async () => {
  const { GET } = await import("./route")
  return (await GET()).json()
}

const post = async (body: unknown = PRESET) => {
  const { POST } = await import("./route")
  return POST(json("POST", body))
}

const put = async (id: string, body: unknown = PRESET) => {
  const { PUT } = await import("./[id]/route")
  return PUT(json("PUT", body), { params: Promise.resolve({ id }) })
}

const del = async (id: string) => {
  const { DELETE } = await import("./[id]/route")
  return DELETE(new Request("http://localhost", { method: "DELETE" }), { params: Promise.resolve({ id }) })
}

const files = () => fs.readdirSync(dir).filter(f => f.endsWith(".json")).sort()

beforeAll(() => {
  base = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), "sdpm-prompts-")))
  dir = path.join(base, "prompts")
  outside = path.join(base, "outside")
  fs.mkdirSync(outside)
  fs.writeFileSync(path.join(outside, "keep.json"), JSON.stringify({ title: "Outside", description: "", body: "x" }))
})

afterAll(() => {
  fs.rmSync(base, { recursive: true, force: true })
})

beforeEach(() => {
  fs.rmSync(dir, { recursive: true, force: true })
})

describe("POST /api/prompts", () => {
  it("creates the directory and writes the preset without its id", async () => {
    const res = await post()
    expect(res.status).toBe(200)
    const { prompt } = await res.json()
    expect(prompt).toEqual({ id: expect.stringMatching(/^[0-9a-f]{32}$/), title: "Board update",
      description: "For the board", body: "Five slides." })
    expect(files()).toEqual([`${prompt.id}.json`])
    expect(JSON.parse(fs.readFileSync(path.join(dir, `${prompt.id}.json`), "utf-8")))
      .toEqual({ title: "Board update", description: "For the board", body: "Five slides." })
  })

  it.each([
    ["a non-object body", ["x"]],
    ["a non-string field", { ...PRESET, title: 3 }],
    ["an empty title", { ...PRESET, title: " " }],
    ["a blank body", { ...PRESET, body: "\n" }],
    ["a title past the limit", { ...PRESET, title: "😀".repeat(101) }],
    ["NUL", { ...PRESET, body: "a\0b" }],
  ])("refuses %s and writes nothing", async (_label, body) => {
    expect((await post(body)).status).toBe(400)
    expect(fs.existsSync(dir) ? files() : []).toEqual([])
  })

  it("accepts a missing description", async () => {
    const res = await post({ title: "T", body: "B" })
    expect((await res.json()).prompt.description).toBe("")
  })

  it("refuses the 51st preset", async () => {
    fs.mkdirSync(dir, { recursive: true })
    for (let n = 1; n <= 49; n++) {
      fs.writeFileSync(path.join(dir, `${n.toString(16).padStart(32, "0")}.json`), JSON.stringify(PRESET))
    }
    expect((await post()).status).toBe(200)
    const res = await post()
    expect(res.status).toBe(400)
    expect(await res.json()).toEqual({ error: "You can save up to 50 prompts" })
    expect(files()).toHaveLength(50)
  })
})

describe("GET /api/prompts", () => {
  it("lists the presets and skips files it cannot use", async () => {
    const { prompt } = await (await post()).json()
    fs.writeFileSync(path.join(dir, `${"d".repeat(32)}.json`), "not json")
    fs.writeFileSync(path.join(dir, `${"e".repeat(32)}.json`), JSON.stringify({ title: "T", body: 3 }))
    fs.writeFileSync(path.join(dir, "notes.json"), JSON.stringify(PRESET))
    fs.symlinkSync(path.join(outside, "keep.json"), path.join(dir, `${"f".repeat(32)}.json`))
    expect(await list()).toEqual({ prompts: [prompt] })
  })

  it("is empty when nothing is saved", async () => {
    expect(await list()).toEqual({ prompts: [] })
  })
})

describe("PUT /api/prompts/[id]", () => {
  it("replaces the preset and keeps its file name", async () => {
    const { prompt } = await (await post()).json()
    const res = await put(prompt.id, { ...PRESET, title: "Monthly report" })
    expect(res.status).toBe(200)
    expect(await res.json()).toEqual({ prompt: { ...prompt, title: "Monthly report" } })
    expect(files()).toEqual([`${prompt.id}.json`])
    expect(JSON.parse(fs.readFileSync(path.join(dir, `${prompt.id}.json`), "utf-8")).title).toBe("Monthly report")
  })

  it("404s a preset that is not there and creates nothing", async () => {
    expect((await put(MISSING)).status).toBe(404)
    expect(files()).toEqual([])
  })

  it.each(["../x", "a".repeat(31), "A".repeat(32)])("400s the id %j", async (id) => {
    expect((await put(id)).status).toBe(400)
  })

  it("400s an invalid body and keeps the file", async () => {
    const { prompt } = await (await post()).json()
    expect((await put(prompt.id, { ...PRESET, title: "" })).status).toBe(400)
    expect(JSON.parse(fs.readFileSync(path.join(dir, `${prompt.id}.json`), "utf-8")).title).toBe("Board update")
  })

  it("does not write through a symlink leading out of the directory", async () => {
    fs.mkdirSync(dir, { recursive: true })
    const id = "f".repeat(32)
    fs.symlinkSync(path.join(outside, "keep.json"), path.join(dir, `${id}.json`))
    expect((await put(id)).status).toBe(400)
    expect(JSON.parse(fs.readFileSync(path.join(outside, "keep.json"), "utf-8")).title).toBe("Outside")
  })
})

describe("DELETE /api/prompts/[id]", () => {
  it("removes the file", async () => {
    const { prompt } = await (await post()).json()
    const res = await del(prompt.id)
    expect(res.status).toBe(200)
    expect(await res.json()).toEqual({ deleted: prompt.id })
    expect(files()).toEqual([])
  })

  it("404s a preset that is not there", async () => {
    expect((await del(MISSING)).status).toBe(404)
  })

  it.each(["../x", "a".repeat(31), "A".repeat(32)])("400s the id %j", async (id) => {
    expect((await del(id)).status).toBe(400)
  })

  it("does not delete through a symlink leading out of the directory", async () => {
    fs.mkdirSync(dir, { recursive: true })
    const id = "f".repeat(32)
    fs.symlinkSync(path.join(outside, "keep.json"), path.join(dir, `${id}.json`))
    expect((await del(id)).status).toBe(400)
    expect(fs.existsSync(path.join(outside, "keep.json"))).toBe(true)
  })
})
