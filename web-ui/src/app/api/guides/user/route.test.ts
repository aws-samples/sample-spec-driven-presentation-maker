// @vitest-environment node
// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * The local guide routes: the name rule, the symlink containment the style route has, and
 * delete / rename. A guide name admits anything a single path component can hold except a
 * dot, so a Japanese name works and `acme.v2` does not — it is also a payload key.
 */

import fs from "fs"
import os from "os"
import path from "path"
import { afterAll, beforeAll, beforeEach, describe, expect, it, vi } from "vitest"

import { RESERVED_GUIDES } from "@/lib/local/guideName"

let base: string
let dir: string
let outside: string

vi.mock("@/lib/local/sdpmPaths", () => ({ getUserGuidesDir: () => dir }))

const GUIDE = "---\ndescription: Mine.\ntags: [composer]\n---\n\nMy rules.\n"

const post = async (name: string, text = GUIDE) => {
  const { POST } = await import("./route")
  return POST(new Request("http://localhost/api/guides/user", {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({ name, text }),
  }))
}

const del = async (name: string) => {
  const { DELETE } = await import("./[name]/route")
  return DELETE(new Request("http://localhost", { method: "DELETE" }), { params: Promise.resolve({ name }) })
}

const patch = async (name: string, newName: string) => {
  const { PATCH } = await import("./[name]/route")
  return PATCH(
    new Request("http://localhost", {
      method: "PATCH",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ newName }),
    }),
    { params: Promise.resolve({ name }) },
  )
}

beforeAll(() => {
  base = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), "sdpm-guide-")))
  dir = path.join(base, "guides")
  outside = path.join(base, "outside")
  fs.mkdirSync(dir)
  fs.mkdirSync(outside)
  fs.writeFileSync(path.join(outside, "keep.md"), "keep")
  fs.symlinkSync(path.join(outside, "keep.md"), path.join(dir, "linked.md"))
  fs.symlinkSync(path.join(outside, "new.md"), path.join(dir, "dangling.md"))
})

afterAll(() => {
  fs.rmSync(base, { recursive: true, force: true })
})

beforeEach(() => {
  for (const name of ["plain.md", "社内標準.md", "ours.md"]) {
    fs.rmSync(path.join(dir, name), { force: true })
  }
})

describe("POST /api/guides/user", () => {
  it("saves a guide as markdown", async () => {
    expect((await post("plain")).status).toBe(200)
    expect(fs.readFileSync(path.join(dir, "plain.md"), "utf-8")).toBe(GUIDE)
  })

  // GUIDE_NAME_MAX is 100 characters, as Python's `len` counts them. `.length` counts UTF-16
  // units, so it halved the budget past the BMP and refused a name `is_guide_name` accepts.
  //
  // 60 emoji, not 100: the filename is what bounds the top of the band. 100 emoji is 403 bytes
  // as `<name>.md` and no filesystem takes it, so a refusal there would prove nothing. 51 to
  // 63 is where the two rules actually disagree about a name that can be written — 102 to 126
  // UTF-16 units, still 100 characters or fewer, still inside 255 bytes.
  it("measures the name in characters, not UTF-16 units", async () => {
    expect((await post("\u{1F600}".repeat(60))).status).toBe(200)
    expect(fs.existsSync(path.join(dir, `${"\u{1F600}".repeat(60)}.md`))).toBe(true)
  })

  it("still refuses a name past the character cap", async () => {
    // ASCII, so the cap is the only thing that can refuse it.
    expect((await post("a".repeat(100))).status).toBe(200)
    expect((await post("a".repeat(101))).status).toBe(400)
  })

  it("accepts a name a style route's regex would refuse", async () => {
    expect((await post("社内標準")).status).toBe(200)
    expect(fs.existsSync(path.join(dir, "社内標準.md"))).toBe(true)
  })

  it.each(["acme.v2", "sub/x", "..", ""])("refuses %j", async (name) => {
    expect((await post(name)).status).toBe(400)
  })

  it("refuses an empty body", async () => {
    expect((await post("plain", "")).status).toBe(400)
    expect(fs.existsSync(path.join(dir, "plain.md"))).toBe(false)
  })

  it("does not write through symlinks leading out of the directory", async () => {
    expect((await post("linked")).status).toBe(400)
    expect((await post("dangling")).status).toBe(400)
    expect(fs.readFileSync(path.join(outside, "keep.md"), "utf-8")).toBe("keep")
    expect(fs.existsSync(path.join(outside, "new.md"))).toBe(false)
  })

  // A guide only reaches a role through its tags, and only gets opened through its
  // description. A file saved without either is in no hand-over, and the route answering
  // 200 was the author's only signal. guideMeta.test.ts holds the grammar case by case;
  // these are the three that used to be written.
  it.each([
    ["a tag no role reads", "---\ndescription: Mine.\ntags: [review]\n---\n\nMy rules.\n", "tag-value"],
    ["no tags at all", "---\ndescription: Mine.\n---\n\nMy rules.\n", "tags"],
    ["a --- line and nothing else", "---\nMy rules.\n", "frontmatter"],
  ])("refuses %s, and writes nothing", async (_label, text, category) => {
    const res = await post("unreachable", text)
    expect(res.status).toBe(400)
    expect(await res.json()).toMatchObject({ category })
    expect(fs.existsSync(path.join(dir, "unreachable.md"))).toBe(false)
  })
})

describe("DELETE /api/guides/user/[name]", () => {
  it("removes the file", async () => {
    await post("plain")
    expect((await del("plain")).status).toBe(200)
    expect(fs.existsSync(path.join(dir, "plain.md"))).toBe(false)
  })

  it("404s a guide that is not there", async () => {
    expect((await del("no-such-guide")).status).toBe(404)
  })

  it("400s a bad name", async () => {
    expect((await del("acme.v2")).status).toBe(400)
  })
})

describe("PATCH /api/guides/user/[name]", () => {
  it("renames the file", async () => {
    await post("plain")
    const res = await patch("plain", "ours")
    expect(res.status).toBe(200)
    expect(await res.json()).toEqual({ renamed: { from: "plain", to: "ours" } })
    expect(fs.existsSync(path.join(dir, "ours.md"))).toBe(true)
    expect(fs.existsSync(path.join(dir, "plain.md"))).toBe(false)
  })

  it("404s a source that is not there", async () => {
    expect((await patch("no-such-guide", "ours")).status).toBe(404)
  })

  it("409s a destination that already exists", async () => {
    await post("plain")
    await post("ours")
    expect((await patch("plain", "ours")).status).toBe(409)
    expect(fs.existsSync(path.join(dir, "plain.md"))).toBe(true)
  })

  it.each(["acme.v2", "sub/x", ""])("400s the new name %j", async (newName) => {
    await post("plain")
    expect((await patch("plain", newName)).status).toBe(400)
  })
})

describe("the reserved names", () => {
  // `build_collection` refuses one of these from the user's directory, so a file written
  // under one is reported `reserved-name` and read by nothing. Before this check both
  // routes reported success and left exactly that file behind — and this surface has no
  // caller that renders the collection's `invalid` list, so the author heard nothing at all.
  it.each(RESERVED_GUIDES)("refuses POST of %s and writes nothing", async (name) => {
    const res = await post(name)
    expect(res.status).toBe(400)
    expect(await res.json()).toMatchObject({ error: expect.stringContaining("cannot take its name") })
    expect(fs.readdirSync(dir)).not.toContain(`${name}.md`)
  })

  it.each(RESERVED_GUIDES)("refuses a rename onto %s and keeps the source", async (name) => {
    await post("mine")
    const res = await patch("mine", name)
    expect(res.status).toBe(400)
    expect(await res.json()).toMatchObject({ error: expect.stringContaining("cannot take its name") })
    expect(fs.readdirSync(dir)).toContain("mine.md")
    expect(fs.readdirSync(dir)).not.toContain(`${name}.md`)
  })

  it("still allows a name that only contains a reserved one", async () => {
    const res = await post("slide-json-spec-notes")
    expect(res.status).toBe(200)
    expect(fs.readdirSync(dir)).toContain("slide-json-spec-notes.md")
  })
})
