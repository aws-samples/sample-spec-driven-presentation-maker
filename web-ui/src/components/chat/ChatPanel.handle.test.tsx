// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * ChatPanel's handle (Local mode): `sendMessage` resolves true once the message is in the chat,
 * while the agent's turn still runs; a turn that then fails calls `onTurnFailed` once and
 * nothing rejects; a message the chat refuses resolves false.
 */

import { createRef } from "react"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { act, waitFor } from "@testing-library/react"
import { renderWithIntl } from "@/test/renderWithIntl"

const { invokeAgentCore, getChatHistory } = vi.hoisted(() => ({ invokeAgentCore: vi.fn(), getChatHistory: vi.fn() }))

vi.mock("@/lib/mode", async (importOriginal) => ({ ...(await importOriginal<typeof import("@/lib/mode")>()), IS_LOCAL: true }))
vi.mock("@/hooks/useAuth", () => {
  const auth = { isAuthenticated: true, user: { id_token: "tok", access_token: "at", profile: { sub: "u1" } }, accessTokenForRun: () => "at" }
  return { useAuth: () => auth }
})
vi.mock("@/hooks/UseMobile", () => ({ useIsMobile: () => false }))
vi.mock("sonner", () => ({ toast: Object.assign(vi.fn(), { dismiss: vi.fn(), info: vi.fn(), error: vi.fn() }) }))
vi.mock("@/services/agentCoreService", () => ({
  generateSessionId: () => "s".repeat(36),
  setAgentConfig: vi.fn(),
  stopRuntimeSession: vi.fn(),
  invokeAgentCore,
  resumeLocalAgent: vi.fn(async () => ({ working: false, completion: "" })),
}))
vi.mock("@/services/deckService", () => ({
  createReview: vi.fn(),
  getChatHistory,
  patchDeck: vi.fn(),
  batchGetSlidePreviewUrls: vi.fn(async () => new Map()),
  fetchStyles: vi.fn(async () => []),
  fetchTemplates: vi.fn(async () => []),
  listPromptPresets: vi.fn(async () => []),
}))
vi.mock("@/services/kiroSessionsService", () => ({ forkKiroSession: vi.fn(), listKiroSessions: vi.fn(async () => ({ recent: [] })) }))

import { ChatPanel, type ChatPanelHandle } from "./ChatPanel"

const fetchMock = vi.fn<(...args: unknown[]) => Promise<Response>>(async () => new Response("{}", { headers: { "content-type": "application/json" } }))

function deferred() {
  let resolve!: () => void
  let reject!: (err: Error) => void
  const promise = new Promise<void>((res, rej) => { resolve = res; reject = rej })
  return { promise, resolve, reject }
}

async function renderPanel() {
  const ref = createRef<ChatPanelHandle>()
  renderWithIntl(<ChatPanel ref={ref} deckId="d1" />)
  await waitFor(() => expect(getChatHistory).toHaveBeenCalled())
  return ref
}

describe("ChatPanel handle sendMessage", () => {
  beforeEach(() => {
    vi.clearAllMocks()
    vi.stubGlobal("fetch", fetchMock)
    Element.prototype.scrollIntoView = vi.fn()
    getChatHistory.mockResolvedValue({ messages: [], truncated: false })
  })
  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it("resolves true while the agent's turn is still running", async () => {
    const turn = deferred()
    invokeAgentCore.mockImplementation(() => turn.promise)
    const ref = await renderPanel()
    const onTurnFailed = vi.fn()
    let ok: boolean | undefined
    await act(async () => { ok = await ref.current!.sendMessage("fix slide 2", { displayContent: "Fix", onTurnFailed }) })
    expect(ok).toBe(true)
    expect(invokeAgentCore).toHaveBeenCalledTimes(1)
    await act(async () => { turn.resolve() })
    expect(onTurnFailed).not.toHaveBeenCalled()
  })

  it("calls onTurnFailed once when the turn fails after the message was in the chat, and rejects nothing", async () => {
    const turn = deferred()
    invokeAgentCore.mockImplementation(() => turn.promise)
    const ref = await renderPanel()
    const onTurnFailed = vi.fn()
    let sent: Promise<boolean> | undefined
    await act(async () => { sent = ref.current!.sendMessage("fix slide 2", { onTurnFailed }) })
    await expect(sent).resolves.toBe(true)
    expect(onTurnFailed).not.toHaveBeenCalled()
    await act(async () => { turn.reject(new Error("network down")) })
    await waitFor(() => expect(onTurnFailed).toHaveBeenCalledTimes(1))
  })

  it("resolves false when the chat refuses the message", async () => {
    const ref = await renderPanel()
    const onTurnFailed = vi.fn()
    let ok: boolean | undefined
    await act(async () => { ok = await ref.current!.sendMessage("   ", { onTurnFailed }) })
    expect(ok).toBe(false)
    expect(invokeAgentCore).not.toHaveBeenCalled()
    expect(onTurnFailed).not.toHaveBeenCalled()
  })
})
