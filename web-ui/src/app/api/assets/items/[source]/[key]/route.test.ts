// @vitest-environment node
// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/** Local asset item routes: PATCH and DELETE, their guards, statuses and the disabled-list cleanup. */
import { beforeEach, describe, expect, it, vi } from "vitest"

import type { EngineHandler, EngineRequest } from "@/test/fakeAssetEngine"

const engine = vi.hoisted(() => ({ handler: (() => ({})) as EngineHandler, calls: [] as EngineRequest[] }))
const paths = vi.hoisted(() => ({ state: {} as Record<string, unknown>, updateState: null as unknown as ReturnType<typeof vi.fn> }))
vi.mock("child_process", async () => {
  const { fakeSpawn } = await import("@/test/fakeAssetEngine")
  const spawn = fakeSpawn(engine)
  return { spawn, default: { spawn } }
})
vi.mock("@/lib/local/sdpmPaths", async () => {
  const { vi: v } = await import("vitest")
  paths.updateState = v.fn((key: string, value: unknown) => { paths.state = { ...paths.state, [key]: value } })
  return { SDPM_ROOT: "/nonexistent", getState: () => paths.state, updateState: paths.updateState }
})

import { DELETE, PATCH } from "./route"

const URL_ = "http://127.0.0.1:3000/api/assets/items/my-co/logo"
const params = (source = "my-co", key = "logo") => ({ params: Promise.resolve({ source, key }) })
const json = { "content-type": "application/json" }
const evil = { origin: "https://evil.example", host: "127.0.0.1:3000" }

beforeEach(() => {
  engine.calls.length = 0
  engine.handler = () => ({})
  paths.state = {}
  paths.updateState?.mockClear()
})

describe("PATCH /api/assets/items/[source]/[key]", () => {
  const patch = (body: unknown, headers: Record<string, string> = json) =>
    PATCH(new Request(URL_, { method: "PATCH", headers, body: JSON.stringify(body) }), params())

  it("refuses a cross-site request", async () => {
    expect((await patch({ tags: ["a"] }, { ...json, ...evil })).status).toBe(403)
    expect(engine.calls).toHaveLength(0)
  })

  it("requires a JSON body", async () => {
    expect((await patch({ tags: ["a"] }, { "content-type": "text/plain" })).status).toBe(415)
    expect(engine.calls).toHaveLength(0)
  })

  it("needs at least one field", async () => {
    expect((await patch({})).status).toBe(400)
    expect((await patch({ key: null })).status).toBe(400)
    // The Phase 1 rename field is not one of the fields any more.
    expect((await patch({ name: "brand" })).status).toBe(400)
    expect(engine.calls).toHaveLength(0)
  })

  it("sends the rename as new_key and answers the asset", async () => {
    engine.handler = () => ({ asset: { key: "brand" } })
    const res = await patch({ key: "brand", tags: ["x"] })
    expect(res.status).toBe(200)
    expect(await res.json()).toEqual({ asset: { key: "brand" } })
    expect(engine.calls[0]).toEqual({ op: "update", source: "my-co", key: "logo", new_key: "brand", tags: ["x"] })
  })

  it("passes kind and background on, \"\" included (it clears the value)", async () => {
    engine.handler = () => ({ asset: { key: "logo", kind: "logo" } })
    expect((await patch({ kind: "logo", background: "" })).status).toBe(200)
    expect(engine.calls[0]).toEqual({ op: "update", source: "my-co", key: "logo", kind: "logo", background: "" })
  })

  it.each([
    ["read_only", 403],
    ["not_found", 404],
    ["name_taken", 409],
    ["name_invalid", 400],
    ["tags_invalid", 400],
    ["description_too_long", 400],
  ])("maps %s to %i", async (code, status) => {
    engine.handler = () => ({ error: { code, message: "m" } })
    const res = await patch({ description: "d" })
    expect(res.status).toBe(status)
    expect(await res.json()).toEqual({ error: code, message: "m" })
  })
})

describe("DELETE /api/assets/items/[source]/[key]", () => {
  const del = (headers: Record<string, string> = {}, source = "my-co") =>
    DELETE(new Request(URL_, { method: "DELETE", headers }), params(source))

  it("refuses a cross-site request", async () => {
    expect((await del(evil)).status).toBe(403)
    expect(engine.calls).toHaveLength(0)
  })

  it("answers 403 for a built-in or external source", async () => {
    engine.handler = () => ({ error: { code: "read_only", message: "m" } })
    const res = await del({}, "aws")
    expect(res.status).toBe(403)
    expect(paths.updateState).not.toHaveBeenCalled()
  })

  it("drops an emptied source from the disabled list", async () => {
    paths.state = { disabled_asset_sources: ["aws", "my-co"] }
    engine.handler = () => ({ source_emptied: true })
    const res = await del()
    expect(await res.json()).toEqual({ deleted: "my-co/logo", sourceEmptied: true })
    expect(engine.calls[0]).toEqual({ op: "delete_asset", source: "my-co", key: "logo" })
    expect(paths.updateState).toHaveBeenCalledWith("disabled_asset_sources", ["aws"])
  })

  it("leaves the disabled list alone while the source still has assets", async () => {
    paths.state = { disabled_asset_sources: ["my-co"] }
    engine.handler = () => ({ source_emptied: false })
    expect(await (await del()).json()).toEqual({ deleted: "my-co/logo", sourceEmptied: false })
    expect(paths.updateState).not.toHaveBeenCalled()
  })
})
