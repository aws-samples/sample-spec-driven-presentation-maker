// @vitest-environment node
// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/** Local source delete: guard, read-only sources and the disabled-list cleanup. */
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

import { DELETE } from "./route"

const del = (source: string, headers: Record<string, string> = {}) =>
  DELETE(new Request(`http://127.0.0.1:3000/api/assets/sources/${source}`, { method: "DELETE", headers }),
    { params: Promise.resolve({ source }) })

beforeEach(() => {
  engine.calls.length = 0
  paths.state = {}
  paths.updateState?.mockClear()
})

describe("DELETE /api/assets/sources/[source]", () => {
  it("refuses a cross-site request", async () => {
    const res = await del("my-co", { origin: "https://evil.example", host: "127.0.0.1:3000" })
    expect(res.status).toBe(403)
    expect(engine.calls).toHaveLength(0)
  })

  it("answers 403 for a built-in or external source", async () => {
    engine.handler = () => ({ error: { code: "read_only", message: "m" } })
    expect((await del("material")).status).toBe(403)
    expect(paths.updateState).not.toHaveBeenCalled()
  })

  it("deletes the source and drops it from the disabled list", async () => {
    paths.state = { disabled_asset_sources: ["my-co"] }
    engine.handler = () => ({ count: 3, source_emptied: true })
    const res = await del("my-co")
    expect(await res.json()).toEqual({ deleted: "my-co", count: 3 })
    expect(engine.calls[0]).toEqual({ op: "delete_source", source: "my-co" })
    expect(paths.updateState).toHaveBeenCalledWith("disabled_asset_sources", [])
  })
})
