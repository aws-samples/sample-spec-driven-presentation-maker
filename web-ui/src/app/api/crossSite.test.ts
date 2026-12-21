// @vitest-environment node
// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * Every Local POST route refuses a cross-site browser request before doing anything.
 * Local mode has no authentication; POST is the method another site can send without a
 * CORS preflight (text/plain or form bodies), so these routes check `Origin` first.
 * PUT / PATCH / DELETE always need a preflight, which these routes never grant; the PUTs that
 * change kiro-cli (engine, agent selection, model) check `Origin` as well.
 */

import { describe, expect, it, vi } from "vitest"

const sideEffect = vi.fn()
vi.mock("@/lib/local/acp-process", () => new Proxy({}, { get: (_t, key) => (key === "then" ? undefined : key === "pendingOrigins" ? new Map() : sideEffect) }))
vi.mock("@/lib/local/kiro-sessions", () => ({ findSession: sideEffect, listSessions: sideEffect }))
vi.mock("@/lib/local/sdpmPaths", () => ({ getState: sideEffect, updateState: sideEffect, getUserStylesDir: sideEffect, getUserGuidesDir: sideEffect, getUserPromptsDir: sideEffect, getUserConfigDir: sideEffect, getConfiguredOutputDir: () => null, SDPM_ROOT: "/nonexistent" }))
vi.mock("@/lib/local/assetEngine", () => ({ runOp: sideEffect, setSourceEnabled: sideEffect, clearDisabled: sideEffect, sourceDirs: sideEffect, resetAssetEngineCache: sideEffect }))
vi.mock("@/lib/local/libraryEngine", () => ({ runLibrary: sideEffect, libraryFailure: sideEffect, refuseReservedName: sideEffect }))
vi.mock("child_process", () => ({ execFile: sideEffect, execFileSync: sideEffect, default: { execFile: sideEffect, execFileSync: sideEffect } }))

const routes: [string, () => Promise<{ POST: (req: Request) => Promise<Response> | Response }>][] = [
  ["agent/chat", () => import("./agent/chat/route")],
  ["agent/invoke", () => import("./agent/invoke/route")],
  ["agent/load", () => import("./agent/load/route")],
  ["agent/sessions/fork", () => import("./agent/sessions/fork/route")],
  ["agent/stop", () => import("./agent/stop/route")],
  ["agent/steer", () => import("./agent/steer/route")],
  ["assets", () => import("./assets/route")],
  ["assets/sources/enable", () => import("./assets/sources/enable/route")],
  ["attachments", () => import("./attachments/route")],
  ["open", () => import("./open/route")],
  ["org-pack", () => import("./org-pack/route")],
  ["guides/user", () => import("./guides/user/route")],
  ["prompts", () => import("./prompts/route")],
  ["styles/hide", () => import("./styles/hide/route")],
  ["templates/hide", () => import("./templates/hide/route")],
  ["styles/user", () => import("./styles/user/route")],
  ["templates/user", () => import("./templates/user/route")],
]

const putRoutes: [string, () => Promise<{ PUT: (req: Request) => Promise<Response> | Response }>][] = [
  ["agent/engine", () => import("./agent/engine/route")],
  ["agent/definitions", () => import("./agent/definitions/route")],
  ["agent/models", () => import("./agent/models/route")],
]

describe("Local PUT routes that change kiro-cli refuse cross-site requests", () => {
  it.each(putRoutes)("%s", async (name, load) => {
    const { PUT } = await load()
    const req = new Request(`http://127.0.0.1:3000/api/${name}`, {
      method: "PUT",
      headers: { origin: "https://evil.example", "content-type": "application/json" },
      body: JSON.stringify({ engine: "v3", orchestrator: "x.json", sessionId: "s", model: "auto" }),
    })
    const res = await PUT(req)
    expect(res.status).toBe(403)
    expect(sideEffect).not.toHaveBeenCalled()
  })
})

describe("Local prompt preset PUT / DELETE refuse cross-site requests", () => {
  const params = { params: Promise.resolve({ id: "0".repeat(32) }) }
  const headers = { origin: "https://evil.example", "content-type": "application/json" }
  const body = JSON.stringify({ title: "t", description: "", body: "b" })

  it("PUT", async () => {
    const { PUT } = await import("./prompts/[id]/route")
    const res = await PUT(new Request("http://127.0.0.1:3000/api/prompts/x", { method: "PUT", headers, body }), params)
    expect(res.status).toBe(403)
    expect(sideEffect).not.toHaveBeenCalled()
  })

  it("DELETE", async () => {
    const { DELETE } = await import("./prompts/[id]/route")
    const res = await DELETE(new Request("http://127.0.0.1:3000/api/prompts/x", { method: "DELETE", headers }), params)
    expect(res.status).toBe(403)
    expect(sideEffect).not.toHaveBeenCalled()
  })
})

describe("Local POST routes refuse cross-site requests", () => {
  it.each(routes)("%s", async (name, load) => {
    const { POST } = await load()
    const req = new Request(`http://127.0.0.1:3000/api/${name}`, {
      method: "POST",
      headers: { origin: "https://evil.example", "content-type": "text/plain" },
      body: JSON.stringify({ query: "x", deckId: "d", sessionId: "s", messages: [], name: "n", html: "h", text: "t", hidden: true }),
    })
    const res = await POST(req)
    expect(res.status).toBe(403)
    expect(sideEffect).not.toHaveBeenCalled()
  })
})
