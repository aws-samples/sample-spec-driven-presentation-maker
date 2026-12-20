// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * A Local 409 session conflict is shown as its own translated message instead of the
 * generic "Sorry, something went wrong". A Local stream's session notice lands on the reply.
 * A send while the invoke runs is a steer into it, queued until the turn's stream reports it
 * delivered and then shown there; Stop marks an unread one not delivered. Turn events drive `turnActive`; a resume
 * follows the chat's work period (a send during it is a steer into it, Stop ends it).
 */

import { beforeEach, describe, expect, it, vi } from "vitest"
import { act, renderHook } from "@testing-library/react"
import { NextIntlClientProvider } from "next-intl"
import type { ReactNode } from "react"
import en from "../../messages/en.json"

const { invokeAgentCore, resumeLocalAgent, stopLocalAgent, steerLocalAgent, notifyError } = vi.hoisted(() => ({
  invokeAgentCore: vi.fn(), resumeLocalAgent: vi.fn(), stopLocalAgent: vi.fn(), steerLocalAgent: vi.fn(), notifyError: vi.fn(),
}))
vi.mock("@/lib/mode", async (importOriginal) => ({ ...(await importOriginal<typeof import("@/lib/mode")>()), IS_LOCAL: true }))
vi.mock("@/hooks/useAuth", () => {
  const auth = { isAuthenticated: true, user: { access_token: "at", profile: { sub: "u1" } }, accessTokenForRun: () => "at" }
  return { useAuth: () => auth }
})
vi.mock("@/services/agentCoreService", () => ({ invokeAgentCore, resumeLocalAgent, stopRuntimeSession: vi.fn() }))
vi.mock("@/services/localService", () => ({ stopLocalAgent, steerLocalAgent }))
vi.mock("@/lib/errors", () => ({ notifyError }))

import { cutLocalAtPrompt } from "@/components/chat/chatHistory"
import { useChatStream, type Message } from "./useChatStream"

beforeEach(() => {
  vi.clearAllMocks()
})

const wrapper = ({ children }: { children: ReactNode }) => (
  <NextIntlClientProvider locale="en" messages={en} timeZone="UTC">{children}</NextIntlClientProvider>
)

async function lastReplyAfter(error: Error) {
  invokeAgentCore.mockRejectedValueOnce(error)
  const { result } = renderHook(() => useChatStream({ sessionId: "K1", mode: "vibe", deckId: "d1" }), { wrapper })
  let ok: boolean | undefined
  await act(async () => { ok = await result.current.sendMessage("hi") })
  expect(ok).toBe(false)
  return result.current.messages.at(-1)?.content
}

describe("useChatStream session conflicts", () => {
  it.each([
    ["session_busy", en.chat.sessionBusy],
    ["session_locked", en.chat.sessionLocked],
  ])("shows the %s message", async (code, expected) => {
    const error = Object.assign(new Error(`Local agent error: 409: {"code":"${code}"}`), { code })
    expect(await lastReplyAfter(error)).toBe(expected)
  })

  it("keeps the generic message for other failures", async () => {
    expect(await lastReplyAfter(new Error("Local agent error: 500: "))).toBe("Sorry, something went wrong. Please try again.")
  })

  it("shows the message in the reply's blocks too, keeping its tool cards", async () => {
    invokeAgentCore.mockImplementationOnce(async (...args: unknown[]) => {
      const onStreamUpdate = args[2] as (text: string) => void
      const onToolUse = args[5] as (name: string, data: Record<string, unknown>) => void
      onStreamUpdate("Composing.")
      onToolUse("compose_slides", { toolUseId: "t1", input: {} })
      throw new Error("Local agent error: 500: ")
    })
    const { result } = renderHook(() => useChatStream({ sessionId: "K1", mode: "vibe", deckId: "d1" }), { wrapper })
    await act(async () => { await result.current.sendMessage("hi") })
    const reply = result.current.messages.at(-1)!
    expect(reply.content).toBe("Sorry, something went wrong. Please try again.")
    expect(reply.blocks?.map((b) => b.type === "text" ? b.text : b.tool.toolUseId))
      .toEqual(["t1", "Sorry, something went wrong. Please try again."])
  })

  it("keeps the reply's text and adds the reload notice when a reconnect missed part of it", async () => {
    invokeAgentCore.mockImplementationOnce(async (...args: unknown[]) => {
      const onStreamUpdate = args[2] as (text: string) => void
      onStreamUpdate("PART-1")
      throw Object.assign(new Error("Part of the reply was missed"), { code: "replay_incomplete" })
    })
    const { result } = renderHook(() => useChatStream({ sessionId: "K1", mode: "vibe", deckId: "d1" }), { wrapper })
    await act(async () => { await result.current.sendMessage("hi") })
    expect(result.current.messages.at(-1)?.content).toBe(`PART-1\n\n⚠ ${en.chat.errorReplayIncomplete}`)
  })
})

describe("useChatStream local notice", () => {
  it("puts the stream's notice on the reply it opens", async () => {
    invokeAgentCore.mockImplementationOnce(async (...args: unknown[]) => {
      const onStreamUpdate = args[2] as (text: string) => void
      const onSession = args[11] as { onEvent: (ev: unknown, info: { own: boolean }) => void }
      onSession.onEvent({ localNotice: "context_not_carried_over" }, { own: true })
      onStreamUpdate("OK")
      return "OK"
    })
    const { result } = renderHook(() => useChatStream({ sessionId: "K1", mode: "vibe", deckId: "d1" }), { wrapper })
    await act(async () => { await result.current.sendMessage("hi") })
    expect(result.current.messages.map((m) => m.role)).toEqual(["user", "assistant"])
    expect(result.current.messages[1]).toMatchObject({ content: "OK", localNotice: "context_not_carried_over" })
  })
})

describe("useChatStream stopGeneration (local)", () => {
  it("asks the local agent to stop the session", async () => {
    stopLocalAgent.mockResolvedValueOnce(undefined)
    const { result } = renderHook(() => useChatStream({ sessionId: "K1", mode: "vibe", deckId: "d1" }), { wrapper })
    act(() => result.current.stopGeneration())
    expect(stopLocalAgent).toHaveBeenCalledWith({ sessionId: "K1" })
  })

  it("reports a failed stop with the translated message", async () => {
    const error = new Error("HTTP 500")
    stopLocalAgent.mockRejectedValueOnce(error)
    const { result } = renderHook(() => useChatStream({ sessionId: "K1", mode: "vibe", deckId: "d1" }), { wrapper })
    await act(async () => { result.current.stopGeneration() })
    expect(notifyError).toHaveBeenCalledWith(en.chat.errorStopGeneration, error)
  })
})

type Handlers = {
  onStreamUpdate: (text: string) => void
  onSession: { onEvent: (ev: Record<string, unknown>, info: { own: boolean }) => void }
}

/** Capture the handlers of the invoke the hook starts; `finish` ends its stream. */
function captureInvoke() {
  const run: { handlers?: Handlers; finish?: () => void } = {}
  invokeAgentCore.mockImplementationOnce((...args: unknown[]) => new Promise<string>((resolve) => {
    run.handlers = { onStreamUpdate: args[2] as Handlers["onStreamUpdate"], onSession: args[11] as Handlers["onSession"] }
    run.finish = () => resolve("")
  }))
  return run
}

const roles = (messages: Message[]) => messages.map((m) => `${m.role}:${m.content}`)

describe("useChatStream steer (local)", () => {
  it("sends a message while the invoke runs into its session, queues it and shows it where kiro-cli read it", async () => {
    const run = captureInvoke()
    const { result } = renderHook(() => useChatStream({ sessionId: "K1", mode: "vibe", deckId: "d1" }), { wrapper })
    let first: Promise<boolean> | undefined
    act(() => { first = result.current.sendMessage("count", undefined, undefined, undefined, { sessionIdOverride: "C9" }) })
    act(() => { run.handlers!.onStreamUpdate("one two") })

    steerLocalAgent.mockResolvedValueOnce(undefined)
    let ok: boolean | undefined
    await act(async () => { ok = await result.current.sendMessage("stop counting") })
    expect(ok).toBe(true)
    expect(invokeAgentCore).toHaveBeenCalledTimes(1)
    expect(steerLocalAgent).toHaveBeenCalledWith("C9", expect.any(String), "stop counting")
    const id = steerLocalAgent.mock.calls[0][1] as string

    act(() => {
      run.handlers!.onSession.onEvent({ steer: { id, text: "stop counting", state: "accepted" } }, { own: true })
      run.handlers!.onStreamUpdate("one two three")
    })
    expect(roles(result.current.messages)).toEqual(["user:count", "assistant:one two three"])
    expect(result.current.steerQueue).toEqual([expect.objectContaining({ id, state: "waiting", display: "stop counting" })])

    act(() => {
      run.handlers!.onSession.onEvent({ steer: { id, state: "delivered" } }, { own: true })
      run.handlers!.onStreamUpdate("one two three. Stopped.")
    })
    expect(roles(result.current.messages)).toEqual(["user:count", "assistant:one two three", "user:stop counting", "assistant:. Stopped."])
    expect(result.current.messages[2].steerId).toBe(id)
    expect(result.current.steerQueue).toEqual([])
    await act(async () => { run.finish!(); await first })
    expect(result.current.isLoading).toBe(false)
  })

  it("drops the card and tells the user when kiro-cli does not take the message", async () => {
    const run = captureInvoke()
    const { result } = renderHook(() => useChatStream({ sessionId: "K1", mode: "vibe", deckId: "d1" }), { wrapper })
    act(() => { void result.current.sendMessage("count") })
    steerLocalAgent.mockRejectedValueOnce(Object.assign(new Error("Steer failed: 409"), { code: "session_idle" }))
    const onSteerFailed = vi.fn()
    let ok: boolean | undefined
    await act(async () => { ok = await result.current.sendMessage("more", undefined, undefined, undefined, { onSteerFailed }) })
    expect(ok).toBe(false)
    expect(notifyError).toHaveBeenCalledWith(en.chat.steerFailed, expect.any(Error))
    expect(onSteerFailed).toHaveBeenCalledTimes(1)
    expect(result.current.steerQueue).toEqual([])
    expect(roles(result.current.messages)).toEqual(["user:count", "assistant:"])
    await act(async () => { run.finish!() })
  })

  it("marks a message the agent had not read not delivered on Stop", async () => {
    const run = captureInvoke()
    const { result } = renderHook(() => useChatStream({ sessionId: "K1", mode: "vibe", deckId: "d1" }), { wrapper })
    act(() => { void result.current.sendMessage("count") })
    steerLocalAgent.mockResolvedValue(undefined)
    await act(async () => { await result.current.sendMessage("read me") })
    await act(async () => { await result.current.sendMessage("and me") })
    const [read, unread] = steerLocalAgent.mock.calls.map((c) => c[1] as string)
    act(() => {
      run.handlers!.onSession.onEvent({ steer: { id: read, text: "read me", state: "accepted" } }, { own: true })
      run.handlers!.onSession.onEvent({ steer: { id: read, state: "delivered" } }, { own: true })
      run.handlers!.onSession.onEvent({ steer: { id: unread, text: "and me", state: "accepted" } }, { own: true })
    })
    stopLocalAgent.mockResolvedValueOnce(undefined)
    act(() => result.current.stopGeneration())
    expect(result.current.messages.find((m) => m.steerId === read)).toMatchObject({ role: "user", content: "read me" })
    expect(result.current.messages.some((m) => m.steerId === unread)).toBe(false)
    expect(result.current.steerQueue).toEqual([expect.objectContaining({ id: unread, state: "notDelivered", inputText: "and me" })])
    await act(async () => { run.finish!() })
  })
})

describe("useChatStream onAccepted (local)", () => {
  it("calls onAccepted once when a new turn starts, before the turn ends", async () => {
    const run = captureInvoke()
    const { result } = renderHook(() => useChatStream({ sessionId: "K1", mode: "vibe", deckId: "d1" }), { wrapper })
    const onAccepted = vi.fn()
    let sent: Promise<boolean> | undefined
    act(() => { sent = result.current.sendMessage("count", undefined, undefined, undefined, { onAccepted }) })
    expect(onAccepted).toHaveBeenCalledTimes(1)
    expect(result.current.isLoading).toBe(true)
    await act(async () => { run.finish!(); await sent })
    expect(onAccepted).toHaveBeenCalledTimes(1)
  })

  it("calls onAccepted once when a steer is accepted", async () => {
    const run = captureInvoke()
    const { result } = renderHook(() => useChatStream({ sessionId: "K1", mode: "vibe", deckId: "d1" }), { wrapper })
    act(() => { void result.current.sendMessage("count") })
    steerLocalAgent.mockResolvedValueOnce(undefined)
    const onAccepted = vi.fn()
    await act(async () => { await result.current.sendMessage("more", undefined, undefined, undefined, { onAccepted }) })
    expect(onAccepted).toHaveBeenCalledTimes(1)
    await act(async () => { run.finish!() })
    expect(onAccepted).toHaveBeenCalledTimes(1)
  })
})

type ResumeHandlers = Handlers & {
  onResumeAck: (ack: { working: boolean }) => void
  onToolUse: (name: string, data: Record<string, unknown>) => void
}

/** Capture the resume the hook starts; `finish` ends its stream, its signal's abort rejects it. */
function captureResume() {
  const run: { sessionId?: string; handlers?: ResumeHandlers; signal?: AbortSignal; finish?: (working?: boolean) => void } = {}
  resumeLocalAgent.mockImplementationOnce((sessionId: string, handlers: ResumeHandlers, { signal }: { signal: AbortSignal }) =>
    new Promise((resolve, reject) => {
      Object.assign(run, { sessionId, handlers, signal })
      run.finish = (working = true) => resolve({ working, completion: "" })
      signal.addEventListener("abort", () => reject(new DOMException("Aborted", "AbortError")))
    }))
  return run
}

const render = (options: { onSendComplete?: () => void; onTurnEnd?: () => void } = {}) =>
  renderHook(() => useChatStream({ sessionId: "K1", mode: "vibe", deckId: "d1", ...options }), { wrapper })

describe("useChatStream turns (local)", () => {
  it("drives turnActive from turn events while the period stays open, and calls onTurnEnd", async () => {
    const run = captureInvoke()
    const onTurnEnd = vi.fn()
    const { result } = render({ onTurnEnd })
    let done: Promise<boolean> | undefined
    act(() => { done = result.current.sendMessage("make it") })
    act(() => { run.handlers!.onSession.onEvent({ turn: { id: "t1", why: "prompt", text: "make it" } }, { own: true }) })
    expect(result.current.turnActive).toBe(true)
    act(() => { run.handlers!.onSession.onEvent({ turnEnd: { id: "t1", how: "finished" } }, { own: true }) })
    expect(result.current.turnActive).toBe(false)
    expect(result.current.isLoading).toBe(true)
    expect(onTurnEnd).toHaveBeenCalledTimes(1)
    act(() => { run.handlers!.onSession.onEvent({ turn: { id: "t2", why: "wake", text: "" } }, { own: true }) })
    expect(result.current.turnActive).toBe(true)
    act(() => { run.handlers!.onSession.onEvent({ work: { state: "idle", how: "finished" } }, { own: true }) })
    expect(result.current.turnActive).toBe(false)
    await act(async () => { run.finish!(); await done })
    expect(result.current.isLoading).toBe(false)
  })

  it("keeps a task card running across turnEnd and a wake turn until taskEnd", async () => {
    invokeAgentCore.mockImplementationOnce(async (...args: unknown[]) => {
      const onToolUse = args[5] as (name: string, data: Record<string, unknown>) => void
      const onSession = args[11] as Handlers["onSession"]
      onSession.onEvent({ turn: { id: "t1", why: "prompt", text: "make it" } }, { own: true })
      onToolUse("compose_slides", { toolUseId: "c1", input: {} })
      onToolUse("compose_slides", { toolUseId: "c1", taskStarted: true, task: { id: "k1", state: "running" } })
      onSession.onEvent({ turnEnd: { id: "t1", how: "finished" } }, { own: true })
      onSession.onEvent({ turn: { id: "t2", why: "wake", text: "" } }, { own: true })
      return ""
    })
    const { result } = render()
    await act(async () => { await result.current.sendMessage("make it") })
    const tool = () => result.current.messages.flatMap((m) => m.toolUses).find((t) => t.toolUseId === "c1")
    expect(tool()?.task).toEqual({ id: "k1", state: "running" })
  })
})

describe("useChatStream resume (local)", () => {
  const history: Message[] = [
    { role: "user", content: "earlier", toolUses: [] },
    { role: "assistant", content: "earlier reply", toolUses: [] },
    { role: "user", content: "make it", toolUses: [] },
    { role: "assistant", content: "stale partial", toolUses: [] },
  ]

  it("rebuilds the replayed period from its prompt, once", async () => {
    const run = captureResume()
    const { result } = render()
    act(() => { result.current.setMessages(history) })
    const cut = vi.fn((prompt: string) => history.slice(0, history.findLastIndex((m) => m.role === "user" && m.content === prompt)))
    let done: Promise<boolean | undefined> | undefined
    act(() => { done = result.current.resume(cut) })
    expect(run.sessionId).toBe("K1")
    act(() => {
      run.handlers!.onResumeAck({ working: true })
      run.handlers!.onSession.onEvent({ work: { state: "busy" } }, { own: false })
      run.handlers!.onSession.onEvent({ turn: { id: "t1", why: "prompt", text: "make it" } }, { own: false })
      run.handlers!.onStreamUpdate("On it")
    })
    expect(cut).toHaveBeenCalledWith("make it")
    expect(roles(result.current.messages)).toEqual(["user:earlier", "assistant:earlier reply", "user:make it", "assistant:On it"])
    expect(result.current.isLoading).toBe(true)
    await act(async () => { run.finish!(); await done })
  })

  it("a replay whose middle the server dropped rebuilds from its prompt: no copy of a saved reply or steer, the dropped part is gone", async () => {
    // .chat.json holds the whole period: the reply, a steer and the reply after it.
    const saved: Message[] = [
      ...history.slice(0, 3),
      { role: "assistant", content: "head and tail", toolUses: [] },
      { role: "user", content: "also this", toolUses: [], steerId: "s1" },
      { role: "assistant", content: "More", toolUses: [] },
    ]
    const run = captureResume()
    const { result } = render()
    act(() => { result.current.setMessages(saved) })
    const cut = vi.fn((prompt: string) => cutLocalAtPrompt(saved, prompt))
    let done: Promise<boolean | undefined> | undefined
    act(() => { done = result.current.resume(cut) })
    // The buffer kept the period's opening (work, its prompt) and lost the reply's head.
    act(() => {
      run.handlers!.onResumeAck({ working: true })
      run.handlers!.onSession.onEvent({ work: { state: "busy" } }, { own: false })
      run.handlers!.onSession.onEvent({ turn: { id: "t1", why: "prompt", text: "make it" } }, { own: false })
      run.handlers!.onStreamUpdate("tail")
      run.handlers!.onSession.onEvent({ steer: { id: "s1", text: "also this", state: "accepted" } }, { own: false })
      run.handlers!.onSession.onEvent({ steer: { id: "s1", state: "delivered" } }, { own: false })
      run.handlers!.onStreamUpdate("tailMore")
    })
    expect(cut).toHaveBeenCalledTimes(1)
    expect(cut).toHaveBeenCalledWith("make it")
    expect(roles(result.current.messages)).toEqual(["user:earlier", "assistant:earlier reply", "user:make it", "assistant:tail", "user:also this", "assistant:More"])
    await act(async () => { run.finish!(); await done })
  })

  it("shows a steer the replayed period has not read as a card, once", async () => {
    const run = captureResume()
    const { result } = render()
    let done: Promise<boolean | undefined> | undefined
    act(() => { done = result.current.resume(() => []) })
    act(() => {
      run.handlers!.onResumeAck({ working: true })
      run.handlers!.onSession.onEvent({ turn: { id: "t1", why: "prompt", text: "make it" } }, { own: false })
      run.handlers!.onStreamUpdate("On it")
      run.handlers!.onSession.onEvent({ steer: { id: "s1", text: "also this", state: "accepted" } }, { own: false })
      run.handlers!.onSession.onEvent({ steer: { id: "s1", text: "also this", state: "accepted" } }, { own: false })
    })
    expect(result.current.steerQueue).toEqual([expect.objectContaining({ id: "s1", state: "waiting", display: "also this" })])
    expect(roles(result.current.messages)).toEqual(["user:make it", "assistant:On it"])
    await act(async () => { run.finish!(); await done })
  })

  it("resolves undefined when the stream request fails", async () => {
    resumeLocalAgent.mockImplementationOnce(async () => { throw new Error("Local stream error: 500") })
    const error = vi.spyOn(console, "error").mockImplementation(() => {})
    const { result } = render()
    let resolved: boolean | undefined = false
    await act(async () => { resolved = await result.current.resume(() => []) })
    expect(resolved).toBeUndefined()
    expect(result.current.isLoading).toBe(false)
    error.mockRestore()
  })

  it("turns a send during the followed period into a steer, and a send after it into an invoke", async () => {
    const run = captureResume()
    const onSendComplete = vi.fn()
    const { result } = render({ onSendComplete })
    let done: Promise<boolean | undefined> | undefined
    act(() => { done = result.current.resume(() => []) })
    act(() => { run.handlers!.onResumeAck({ working: true }) })
    steerLocalAgent.mockResolvedValueOnce(undefined)
    await act(async () => { await result.current.sendMessage("more") })
    expect(steerLocalAgent).toHaveBeenCalledWith("K1", expect.any(String), "more")
    expect(invokeAgentCore).not.toHaveBeenCalled()

    let resolved: boolean | undefined
    await act(async () => { run.finish!(); resolved = await done })
    expect(resolved).toBe(true)
    expect(result.current.isLoading).toBe(false)
    expect(onSendComplete).toHaveBeenCalledTimes(1)
    expect(onSendComplete).toHaveBeenCalledWith("K1")
    invokeAgentCore.mockResolvedValueOnce("")
    await act(async () => { await result.current.sendMessage("next") })
    expect(invokeAgentCore).toHaveBeenCalledTimes(1)
  })

  it("holds a send until the resume answers", async () => {
    const run = captureResume()
    const { result } = render()
    act(() => { void result.current.resume(() => []) })
    steerLocalAgent.mockResolvedValueOnce(undefined)
    let sent: Promise<boolean> | undefined
    act(() => { sent = result.current.sendMessage("waiting") })
    await act(async () => { await Promise.resolve() })
    expect(steerLocalAgent).not.toHaveBeenCalled()
    expect(invokeAgentCore).not.toHaveBeenCalled()
    await act(async () => { run.handlers!.onResumeAck({ working: true }); await sent })
    expect(steerLocalAgent).toHaveBeenCalledWith("K1", expect.any(String), "waiting")
    await act(async () => { run.finish!() })
  })

  it("ends the followed period on Stop", async () => {
    const run = captureResume()
    const { result } = render()
    let done: Promise<boolean | undefined> | undefined
    act(() => { done = result.current.resume(() => []) })
    act(() => { run.handlers!.onResumeAck({ working: true }) })
    stopLocalAgent.mockResolvedValueOnce(undefined)
    let resolved: boolean | undefined = false
    await act(async () => { result.current.stopGeneration(); resolved = await done })
    expect(run.signal!.aborted).toBe(true)
    expect(stopLocalAgent).toHaveBeenCalledWith({ sessionId: "K1" })
    expect(resolved).toBeUndefined()
    expect(result.current.isLoading).toBe(false)
  })

  it("lets a resume for another session id replace the one in flight", async () => {
    const first = captureResume()
    const second = captureResume()
    const { result, rerender } = renderHook(({ sessionId }) => useChatStream({ sessionId, mode: "vibe", deckId: "d1" }), { wrapper, initialProps: { sessionId: "d1-padded" } })
    let firstDone: Promise<boolean | undefined> | undefined
    act(() => { firstDone = result.current.resume(() => []) })
    act(() => { first.handlers!.onResumeAck({ working: true }) })
    rerender({ sessionId: "K1" })
    let secondDone: Promise<boolean | undefined> | undefined
    act(() => { secondDone = result.current.resume(() => []) })
    expect(first.signal!.aborted).toBe(true)
    expect(second.sessionId).toBe("K1")
    let firstResult: boolean | undefined = false
    await act(async () => { firstResult = await firstDone })
    expect(firstResult).toBeUndefined()
    act(() => { second.handlers!.onResumeAck({ working: true }) })
    expect(result.current.isLoading).toBe(true)
    await act(async () => { second.finish!(); await secondDone })
    expect(result.current.isLoading).toBe(false)
  })

  it("joins the resume in flight for the same session", async () => {
    const run = captureResume()
    const { result } = render()
    let firstDone: Promise<boolean | undefined> | undefined
    let secondDone: Promise<boolean | undefined> | undefined
    act(() => { firstDone = result.current.resume(() => []) })
    act(() => { secondDone = result.current.resume(() => []) })
    expect(resumeLocalAgent).toHaveBeenCalledTimes(1)
    expect(run.signal!.aborted).toBe(false)
    act(() => { run.handlers!.onResumeAck({ working: true }) })
    let results: (boolean | undefined)[] = []
    await act(async () => { run.finish!(); results = await Promise.all([firstDone, secondDone]) })
    expect(results).toEqual([true, true])
  })

  it("resolves false when nothing runs, and undefined while a send's invoke runs", async () => {
    resumeLocalAgent.mockImplementationOnce(async (_sid: string, h: ResumeHandlers) => {
      h.onResumeAck({ working: false })
      return { working: false, completion: "" }
    })
    const { result } = render()
    let resolved: boolean | undefined = true
    await act(async () => { resolved = await result.current.resume(() => []) })
    expect(resolved).toBe(false)
    expect(result.current.isLoading).toBe(false)

    const run = captureInvoke()
    act(() => { void result.current.sendMessage("count") })
    await act(async () => { resolved = await result.current.resume(() => []) })
    expect(resolved).toBeUndefined()
    expect(resumeLocalAgent).toHaveBeenCalledTimes(1)
    await act(async () => { run.finish!() })
  })

  it("aborts the resume on unmount", async () => {
    const run = captureResume()
    const { result, unmount } = render()
    let done: Promise<boolean | undefined> | undefined
    act(() => { done = result.current.resume(() => []) })
    unmount()
    expect(run.signal!.aborted).toBe(true)
    await expect(done).resolves.toBeUndefined()
  })
})
