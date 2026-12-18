// @vitest-environment node
// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/** Local source enable / disable: guards, the engine's existence check and the state.json write. */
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

import { POST } from "./route"

const post = (body: unknown, headers: Record<string, string> = { "content-type": "application/json" }) =>
  POST(new Request("http://127.0.0.1:3000/api/assets/sources/enable", { method: "POST", headers, body: JSON.stringify(body) }))

beforeEach(() => {
  engine.calls.length = 0
  engine.handler = () => ({ ok: true })
  paths.state = {}
  paths.updateState?.mockClear()
})

describe("POST /api/assets/sources/enable", () => {
  it("refuses a cross-site request", async () => {
    const res = await post({ source: "aws", enabled: false }, {
      "content-type": "application/json", origin: "https://evil.example", host: "127.0.0.1:3000",
    })
    expect(res.status).toBe(403)
    expect(engine.calls).toHaveLength(0)
    expect(paths.updateState).not.toHaveBeenCalled()
  })

  it("requires a JSON body", async () => {
    expect((await post({ source: "aws", enabled: false }, { "content-type": "text/plain" })).status).toBe(415)
  })

  it.each([{ source: "aws" }, { source: "", enabled: true }, { source: "aws", enabled: "no" }])("refuses %j", async (body) => {
    expect((await post(body)).status).toBe(400)
    expect(engine.calls).toHaveLength(0)
  })

  it("checks the source exists, then writes the disabled list", async () => {
    paths.state = { disabled_asset_sources: ["material"] }
    const res = await post({ source: "aws", enabled: false })
    expect(res.status).toBe(200)
    expect(await res.json()).toEqual({ disabled: ["aws", "material"] })
    expect(engine.calls[0]).toEqual({ op: "check_enable_target", source: "aws" })
    expect(paths.updateState).toHaveBeenCalledWith("disabled_asset_sources", ["aws", "material"])

    const again = await post({ source: "aws", enabled: true })
    expect(await again.json()).toEqual({ disabled: ["material"] })
    expect(paths.updateState).toHaveBeenLastCalledWith("disabled_asset_sources", ["material"])
  })

  it("answers 404 and writes nothing for a source that does not exist", async () => {
    engine.handler = () => ({ error: { code: "not_found", message: "m" } })
    expect((await post({ source: "nope", enabled: false })).status).toBe(404)
    expect(paths.updateState).not.toHaveBeenCalled()
  })
})
