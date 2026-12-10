// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * useChatStream in Cloud mode: a send while the session works is a steer, queued until the
 * agent reads it and then shown where it read it; stop sends a cancel; resume rebuilds a
 * working session after a reload; a run starts with a token renewed first when it would not
 * last.
 */

import { beforeEach, describe, expect, it, vi } from "vitest"
import { act, renderHook } from "@testing-library/react"
import { intlWrapper } from "@/test/renderWithIntl"
import en from "../../messages/en.json"
import type { Message, QueuedSteer } from "./useChatStream"

const { invokeAgentCore, steerAgentCore, cancelAgentCore, resumeAgentCore, notifyError } = vi.hoisted(() => ({
  invokeAgentCore: vi.fn(), steerAgentCore: vi.fn(), cancelAgentCore: vi.fn(), resumeAgentCore: vi.fn(), notifyError: vi.fn(),
}))
vi.mock("@/lib/mode", async (importOriginal) => ({ ...(await importOriginal<typeof import("@/lib/mode")>()), IS_LOCAL: false }))
// The real useAuth over a signed-in user whose token has an hour left (oidc.user.expires_in),
// renewing through the provider's UserManager (userManager.signinSilent).
const { oidc, userManager } = vi.hoisted(() => ({
  oidc: { isAuthenticated: true, user: { access_token: "at", expires_in: 3600, profile: { sub: "u1" } } },
  userManager: { signinSilent: vi.fn() },
}))
vi.mock("react-oidc-context", () => ({ useAuth: () => oidc }))
vi.mock("@/components/auth/UserManagerContext", async () => ({
  UserManagerContext: (await import("react")).createContext(userManager),
}))
vi.mock("@/lib/auth", () => ({ createCognitoAuthConfig: () => new Promise(() => {}) }))
vi.mock("@/services/agentCoreService", () => ({
  invokeAgentCore, steerAgentCore, cancelAgentCore, resumeAgentCore, stopRuntimeSession: vi.fn(),
}))
vi.mock("@/services/localService", () => ({ stopLocalAgent: vi.fn() }))
vi.mock("@/lib/errors", () => ({ notifyError }))

import { useChatStream } from "./useChatStream"
import { parseEvent } from "@/services/strandsParser"
import { agentErrorMessage } from "@/lib/agentErrors"

type Handlers = {
  onStreamUpdate: (text: string) => void
  onToolUse: (name: string, data: Record<string, unknown>) => void
  onSession: { onEvent: (ev: Record<string, unknown>, info: { own: boolean }) => void }
}

/** Capture the handlers of the invoke the hook starts; `finish` resolves it (work idle). */
function captureInvoke() {
  const run: { handlers?: Handlers; finish?: () => void } = {}
  invokeAgentCore.mockImplementationOnce((...args: unknown[]) => new Promise<string>((resolve) => {
    run.handlers = {
      onStreamUpdate: args[2] as Handlers["onStreamUpdate"],
      onToolUse: args[5] as Handlers["onToolUse"],
      onSession: args[11] as Handlers["onSession"],
    }
    run.finish = () => resolve("")
  }))
  return run
}

const roles = (messages: Message[]) => messages.map((m) => `${m.role}:${m.content}`)

function renderStream() {
  return renderHook(() => useChatStream({ sessionId: "S1", mode: "spec", deckId: "d1" }), { wrapper: intlWrapper() })
}

beforeEach(() => {
  vi.clearAllMocks()
  oidc.user = { access_token: "at", expires_in: 3600, profile: { sub: "u1" } }
})

const queue = (steers: QueuedSteer[]) => steers.map((s) => `${s.state}:${s.display}`)

/** A steer request the test answers: `resolve` / `reject` it. */
function deferredSteer() {
  const answer: { resolve?: (v: unknown) => void; reject?: (e: Error) => void } = {}
  steerAgentCore.mockImplementationOnce(() => new Promise((resolve, reject) => Object.assign(answer, { resolve, reject })))
  return answer
}

describe("useChatStream (Cloud) steer", () => {
  it("queues a steer until the agent reads it, then shows it there and splits the reply", async () => {
    const run = captureInvoke()
    const { result } = renderStream()
    let first: Promise<boolean> | undefined
    act(() => { first = result.current.sendMessage("make a deck") })
    const h = run.handlers!
    act(() => {
      h.onSession.onEvent({ turn: { id: "p1", why: "prompt", text: "make a deck" } }, { own: true })
      h.onStreamUpdate("Working on it.")
    })
    expect(result.current.isLoading).toBe(true)

    const answer = deferredSteer()
    let sent: Promise<boolean> | undefined
    act(() => { sent = result.current.sendMessage("use blue", undefined, undefined, undefined, { displayContent: "use blue" }) })
    expect(invokeAgentCore).toHaveBeenCalledTimes(1)
    expect(steerAgentCore).toHaveBeenCalledWith("S1", "use blue", "at", expect.any(String))
    // Sending: a card, not a bubble.
    expect(queue(result.current.steerQueue)).toEqual(["sending:use blue"])
    expect(roles(result.current.messages)).toEqual(["user:make a deck", "assistant:Working on it."])

    let ok: boolean | undefined
    await act(async () => { answer.resolve!({ id: "x", as: "steer" }); ok = await sent })
    expect(ok).toBe(true)
    expect(queue(result.current.steerQueue)).toEqual(["waiting:use blue"])

    const steerId = steerAgentCore.mock.calls[0][3] as string
    // Accepted: still waiting, and the reply goes on in the same message.
    act(() => {
      h.onSession.onEvent({ steer: { id: steerId, text: "use blue", state: "accepted" } }, { own: true })
      h.onStreamUpdate("Working on it. Still going.")
    })
    expect(queue(result.current.steerQueue)).toEqual(["waiting:use blue"])
    expect(roles(result.current.messages)).toEqual(["user:make a deck", "assistant:Working on it. Still going."])

    // Delivered: the card leaves, the bubble goes where the agent read it, the reply splits there.
    act(() => {
      h.onSession.onEvent({ steer: { id: steerId, state: "delivered", how: "fold" } }, { own: true })
      h.onStreamUpdate("Working on it. Still going. Blue it is.")
    })
    expect(result.current.steerQueue).toEqual([])
    expect(roles(result.current.messages)).toEqual([
      "user:make a deck", "assistant:Working on it. Still going.", "user:use blue", "assistant: Blue it is.",
    ])
    expect(result.current.messages[2].steerId).toBe(steerId)
    expect(result.current.arrivedSteerIds.has(steerId)).toBe(true)

    await act(async () => { run.finish!(); await first })
    expect(result.current.isLoading).toBe(false)
  })

  it("stops highlighting a delivered steer after a moment", async () => {
    vi.useFakeTimers()
    try {
      const run = captureInvoke()
      const { result } = renderStream()
      act(() => { void result.current.sendMessage("go") })
      steerAgentCore.mockResolvedValueOnce({ id: "x", as: "steer" })
      await act(async () => { await result.current.sendMessage("more") })
      const steerId = steerAgentCore.mock.calls[0][3] as string
      act(() => {
        run.handlers!.onSession.onEvent({ steer: { id: steerId, text: "more", state: "accepted" } }, { own: true })
        run.handlers!.onSession.onEvent({ steer: { id: steerId, state: "delivered", how: "turn" } }, { own: true })
      })
      expect(result.current.arrivedSteerIds.has(steerId)).toBe(true)
      act(() => { vi.advanceTimersByTime(2500) })
      expect(result.current.arrivedSteerIds.size).toBe(0)
      await act(async () => { run.finish!() })
    } finally {
      vi.useRealTimers()
    }
  })

  it("stacks several steers in sent order and shows them in that order when read together", async () => {
    const run = captureInvoke()
    const { result } = renderStream()
    act(() => { void result.current.sendMessage("go") })
    const h = run.handlers!
    act(() => { h.onStreamUpdate("Working.") })
    steerAgentCore.mockResolvedValue({ id: "x", as: "steer" })
    await act(async () => { await result.current.sendMessage("first") })
    await act(async () => { await result.current.sendMessage("second") })
    await act(async () => { await result.current.sendMessage("third") })
    const [a, b, c] = steerAgentCore.mock.calls.map((call) => call[3] as string)
    act(() => {
      h.onSession.onEvent({ steer: { id: a, text: "first", state: "accepted" } }, { own: true })
      h.onSession.onEvent({ steer: { id: b, text: "second", state: "accepted" } }, { own: true })
      h.onSession.onEvent({ steer: { id: c, text: "third", state: "accepted" } }, { own: true })
    })
    expect(queue(result.current.steerQueue)).toEqual(["waiting:first", "waiting:second", "waiting:third"])

    // The next step takes the first two (SteerInbox drains in order); the third waits on.
    act(() => {
      h.onSession.onEvent({ steer: { id: a, state: "delivered", how: "turn" } }, { own: true })
      h.onSession.onEvent({ steer: { id: b, state: "delivered", how: "turn" } }, { own: true })
      h.onSession.onEvent({ turn: { id: "t2", why: "steer", text: "first\n\nsecond" } }, { own: true })
      h.onStreamUpdate("Working.On both.")
    })
    expect(roles(result.current.messages)).toEqual(["user:go", "assistant:Working.", "user:first", "user:second", "assistant:On both."])
    expect(queue(result.current.steerQueue)).toEqual(["waiting:third"])
    await act(async () => { run.finish!() })
  })

  it("shows a steer sent from another tab as a card, then as a bubble where it was read", async () => {
    const run = captureInvoke()
    const { result } = renderStream()
    act(() => { void result.current.sendMessage("go") })
    const h = run.handlers!
    act(() => {
      h.onStreamUpdate("Working.")
      h.onSession.onEvent({ steer: { id: "other", text: "[Attached: a.png (image/png)]\n\nfrom the other tab", state: "accepted" } }, { own: false })
    })
    expect(result.current.steerQueue).toEqual([expect.objectContaining({ id: "other", state: "waiting", inputText: "from the other tab" })])
    expect(roles(result.current.messages)).toEqual(["user:go", "assistant:Working."])
    act(() => {
      h.onSession.onEvent({ steer: { id: "other", state: "delivered", how: "fold" } }, { own: false })
      h.onStreamUpdate("Working. Got it.")
    })
    expect(result.current.steerQueue).toEqual([])
    expect(result.current.messages[2]).toMatchObject({ role: "user", steerId: "other" })
    expect(result.current.messages[2].content).toContain("from the other tab")
    expect(result.current.messages[3].content).toBe(" Got it.")
    await act(async () => { run.finish!() })
  })

  it("updates a tool card started before the steer in place when it completes after it", async () => {
    const run = captureInvoke()
    const { result } = renderStream()
    act(() => { void result.current.sendMessage("go") })
    const h = run.handlers!
    act(() => {
      h.onStreamUpdate("Composing.")
      h.onToolUse("compose_slides", { toolUseId: "t1", input: {} })
    })
    steerAgentCore.mockResolvedValueOnce({ id: "x", as: "steer" })
    await act(async () => { await result.current.sendMessage("shorter please") })
    const steerId = steerAgentCore.mock.calls[0][3] as string
    act(() => {
      h.onSession.onEvent({ steer: { id: steerId, text: "shorter please", state: "accepted" } }, { own: true })
      h.onSession.onEvent({ steer: { id: steerId, state: "delivered", how: "fold" } }, { own: true })
      h.onToolUse("compose_slides", { toolUseId: "t1", completed: true, status: "success", result: { ok: true } })
      h.onStreamUpdate("Composing.Done, shorter.")
    })
    const [, card, steer, after] = result.current.messages
    expect(card.toolUses[0]).toMatchObject({ toolUseId: "t1", status: "success", result: { ok: true } })
    expect(card.blocks?.find((b) => b.type === "tool")).toMatchObject({ tool: { status: "success" } })
    expect(steer).toMatchObject({ role: "user", content: "shorter please" })
    expect(after).toMatchObject({ role: "assistant", content: "Done, shorter.", toolUses: [] })
    await act(async () => { run.finish!() })
  })

  it("shows an error after a steer in the new message and keeps the one before it", async () => {
    const run = captureInvoke()
    const { result } = renderStream()
    act(() => { void result.current.sendMessage("go") })
    const h = run.handlers!
    let completion = ""
    const update = (text: string) => { completion = text; h.onStreamUpdate(text) }
    act(() => {
      update("Composing.")
      h.onToolUse("compose_slides", { toolUseId: "t1", input: {} })
      update("Composing. Started.")
    })
    steerAgentCore.mockResolvedValueOnce({ id: "x", as: "steer" })
    await act(async () => { await result.current.sendMessage("shorter please") })
    const steerId = steerAgentCore.mock.calls[0][3] as string
    act(() => {
      h.onSession.onEvent({ steer: { id: steerId, text: "shorter please", state: "accepted" } }, { own: true })
      h.onSession.onEvent({ steer: { id: steerId, state: "delivered", how: "fold" } }, { own: true })
      parseEvent({ status: "error", error: "boom", code: "throttled" }, completion, update, h.onToolUse)
    })
    const notice = `⚠ ${agentErrorMessage("boom", "throttled")}`
    const [, before, steer, after] = result.current.messages
    expect(before.content).toBe("Composing. Started.")
    expect(before.blocks?.map((b) => b.type === "text" ? b.text : b.tool.toolUseId)).toEqual(["Composing.", "t1", " Started."])
    expect(steer).toMatchObject({ role: "user", content: "shorter please" })
    expect(after.content.trim()).toBe(notice)
    expect(after.blocks?.at(-1)).toMatchObject({ type: "text" })
    expect((after.blocks?.at(-1) as { text: string }).text.trim()).toBe(notice)
    await act(async () => { run.finish!() })
  })

  it("drops the card, tells the user and calls onSteerFailed when the steer is not accepted", async () => {
    const run = captureInvoke()
    const { result } = renderStream()
    act(() => { void result.current.sendMessage("go") })
    const answer = deferredSteer()
    const onSteerFailed = vi.fn()
    let sent: Promise<boolean> | undefined
    act(() => { sent = result.current.sendMessage("more", undefined, undefined, undefined, { onSteerFailed }) })
    expect(queue(result.current.steerQueue)).toEqual(["sending:more"])
    let ok: boolean | undefined
    await act(async () => { answer.reject!(new Error("timeout")); ok = await sent })
    expect(ok).toBe(false)
    expect(notifyError).toHaveBeenCalledWith(en.chat.steerFailed, expect.any(Error))
    expect(onSteerFailed).toHaveBeenCalledTimes(1)
    expect(result.current.steerQueue).toEqual([])
    expect(roles(result.current.messages)).toEqual(["user:go", "assistant:"])
    await act(async () => { run.finish!() })
  })

  it("keeps a steer the stream accepted when its answer is lost", async () => {
    const run = captureInvoke()
    const { result } = renderStream()
    act(() => { void result.current.sendMessage("go") })
    const answer = deferredSteer()
    const onSteerFailed = vi.fn()
    let sent: Promise<boolean> | undefined
    act(() => { sent = result.current.sendMessage("more", undefined, undefined, undefined, { onSteerFailed }) })
    const steerId = steerAgentCore.mock.calls[0][3] as string
    act(() => { run.handlers!.onSession.onEvent({ steer: { id: steerId, text: "more", state: "accepted" } }, { own: true }) })
    let ok: boolean | undefined
    await act(async () => { answer.reject!(new Error("timeout")); ok = await sent })
    expect(ok).toBe(true)
    expect(onSteerFailed).not.toHaveBeenCalled()
    expect(notifyError).not.toHaveBeenCalled()
    expect(queue(result.current.steerQueue)).toEqual(["waiting:more"])
    await act(async () => { run.finish!() })
  })

  it("keeps a steer the stop discarded as not delivered until it is dismissed", async () => {
    const run = captureInvoke()
    const { result } = renderStream()
    act(() => { void result.current.sendMessage("go") })
    steerAgentCore.mockResolvedValueOnce({ id: "x", as: "steer" })
    await act(async () => { await result.current.sendMessage("more") })
    const steerId = steerAgentCore.mock.calls[0][3] as string
    act(() => {
      run.handlers!.onSession.onEvent({ steer: { id: steerId, text: "more", state: "accepted" } }, { own: true })
      run.handlers!.onSession.onEvent({ steer: { id: steerId, state: "discarded", how: "cancelled" } }, { own: true })
    })
    expect(queue(result.current.steerQueue)).toEqual(["notDelivered:more"])
    expect(result.current.messages.some((m) => m.steerId === steerId)).toBe(false)
    await act(async () => { run.finish!() })
    expect(queue(result.current.steerQueue)).toEqual(["notDelivered:more"])
    act(() => result.current.dismissSteer(steerId))
    expect(result.current.steerQueue).toEqual([])
  })

  it("marks a steer the work ended without reading not delivered", async () => {
    const run = captureInvoke()
    const { result } = renderStream()
    let first: Promise<boolean> | undefined
    act(() => { first = result.current.sendMessage("go") })
    steerAgentCore.mockResolvedValueOnce({ id: "x", as: "steer" })
    await act(async () => { await result.current.sendMessage("more") })
    expect(queue(result.current.steerQueue)).toEqual(["waiting:more"])
    await act(async () => { run.finish!(); await first })
    expect(queue(result.current.steerQueue)).toEqual(["notDelivered:more"])
  })

  it("shows a steer that became a turn at its turn", async () => {
    const run = captureInvoke()
    const { result } = renderStream()
    act(() => { void result.current.sendMessage("go") })
    steerAgentCore.mockResolvedValueOnce({ id: "x", as: "turn" })
    await act(async () => { await result.current.sendMessage("and then") })
    const steerId = steerAgentCore.mock.calls[0][3] as string
    act(() => { run.handlers!.onSession.onEvent({ turn: { id: steerId, why: "prompt", text: "and then" } }, { own: true }) })
    expect(roles(result.current.messages)).toEqual(["user:go", "user:and then", "assistant:"])
    expect(result.current.steerQueue).toEqual([])
    await act(async () => { run.finish!() })
  })
})

describe("useChatStream (Cloud) background compose", () => {
  const compose = (messages: Message[]) => messages.flatMap((m) => m.toolUses).find((t) => t.name === "compose_slides")

  /** A prompt that dispatches compose in the background, then its turn ends. */
  function dispatch() {
    const run = captureInvoke()
    const rendered = renderStream()
    let sent: Promise<boolean> | undefined
    act(() => { sent = rendered.result.current.sendMessage("make it") })
    const h = run.handlers!
    act(() => {
      h.onSession.onEvent({ turn: { id: "p1", why: "prompt", text: "make it" } }, { own: true })
      h.onStreamUpdate("Composing.")
      h.onToolUse("compose_slides", { toolUseId: "c1", name: "compose_slides", input: {}, started: true })
      h.onToolUse("compose_slides", { toolUseId: "c1", name: "compose_slides", taskStarted: true, task: { id: "t-1", state: "running" } })
      h.onSession.onEvent({ turnEnd: { id: "p1", how: "finished" } }, { own: true })
    })
    return { ...rendered, run, h, sent: () => sent }
  }

  it("keeps the compose card running across a steer turn and closes it with the report", async () => {
    const { result, run, h, sent } = dispatch()
    expect(compose(result.current.messages)).toMatchObject({ task: { state: "running" } })
    expect(compose(result.current.messages)?.status).toBeUndefined()
    expect(result.current.isLoading).toBe(true)
    expect(result.current.turnActive).toBe(false)

    steerAgentCore.mockResolvedValueOnce({ id: "x", as: "steer" })
    await act(async () => { await result.current.sendMessage("use blue") })
    const steerId = steerAgentCore.mock.calls[0][3] as string
    act(() => {
      h.onSession.onEvent({ steer: { id: steerId, text: "use blue", state: "accepted" } }, { own: true })
      h.onSession.onEvent({ steer: { id: steerId, state: "delivered", how: "turn" } }, { own: true })
      h.onSession.onEvent({ turn: { id: steerId, why: "steer", text: "use blue" } }, { own: true })
    })
    expect(result.current.turnActive).toBe(true)
    act(() => {
      h.onStreamUpdate("Composing.\n\nBlue it is.")
      h.onSession.onEvent({ turnEnd: { id: steerId, how: "finished" } }, { own: true })
      h.onToolUse("compose_slides", { toolUseId: "c1", name: "compose_slides", stream: true, data: { status: "starting", group: 1 } })
    })
    expect(result.current.turnActive).toBe(false)
    const [, card, steer, after] = result.current.messages
    expect(card.toolUses[0]).toMatchObject({ task: { state: "running" }, streamMessages: [{ status: "starting", group: 1 }] })
    expect(steer).toMatchObject({ role: "user", content: "use blue", steerId })
    expect(after).toMatchObject({ role: "assistant", toolUses: [] })

    act(() => {
      h.onToolUse("compose_slides", {
        toolUseId: "c1", name: "compose_slides", completed: true, status: "success",
        result: { status: "success" }, task: { id: "t-1", state: "completed" },
      })
      h.onSession.onEvent({ turn: { id: "w1", why: "wake", text: "" } }, { own: false })
    })
    expect(compose(result.current.messages)).toMatchObject({ status: "success", task: { state: "completed" } })
    expect(result.current.messages[1].blocks?.find((b) => b.type === "tool")).toMatchObject({ tool: { status: "success" } })
    expect(result.current.turnActive).toBe(true)
    act(() => { h.onSession.onEvent({ work: { state: "idle", how: "finished" } }, { own: false }) })
    expect(result.current.turnActive).toBe(false)
    await act(async () => { run.finish!(); await sent() })
    expect(result.current.isLoading).toBe(false)
  })

  it("leaves a cancelled task without a status", async () => {
    const { result, run, h } = dispatch()
    act(() => {
      h.onToolUse("compose_slides", {
        toolUseId: "c1", name: "compose_slides", completed: true, status: undefined,
        result: {}, task: { id: "t-1", state: "cancelled" },
      })
    })
    const card = compose(result.current.messages)
    expect(card?.status).toBeUndefined()
    expect(card?.task?.state).toBe("cancelled")
    await act(async () => { run.finish!() })
  })

  it("puts a composer note in a message of its own and later text after it", async () => {
    const { result, run, h } = dispatch()
    const note = { composerNote: { toolUseId: "c1", group: 2, slugs: "intro, agenda", text: "Applied blue." } }
    act(() => {
      h.onSession.onEvent(note, { own: false })
      h.onSession.onEvent(note, { own: false })
      h.onSession.onEvent({ turn: { id: "r1", why: "report", text: "" } }, { own: false })
      h.onStreamUpdate("Composing.\n\nNoted.")
    })
    const [, , noteMsg, after, ...rest] = result.current.messages
    expect(noteMsg).toMatchObject({ role: "assistant", content: "", composerNote: { group: 2, slugs: "intro, agenda", text: "Applied blue." } })
    expect(after).toMatchObject({ role: "assistant", content: "\n\nNoted." })
    expect(rest).toEqual([])
    await act(async () => { run.finish!() })
  })

  it("marks a composer note a Stop dropped as not delivered", async () => {
    const { result, run, h } = dispatch()
    const note = { toolUseId: "c1", group: 2, slugs: "intro", text: "Applied blue." }
    act(() => {
      h.onSession.onEvent({ composerNote: note }, { own: false })
      h.onSession.onEvent({ composerNote: { ...note, state: "discarded", how: "cancelled" } }, { own: false })
    })
    const notes = result.current.messages.filter((m) => m.composerNote)
    expect(notes).toHaveLength(1)
    expect(notes[0].composerNote).toMatchObject({ group: 2, text: "Applied blue.", failed: true })
    await act(async () => { run.finish!() })
  })

  it("keeps a steer queued between turns until it is delivered", async () => {
    const { result, run, h } = dispatch()
    steerAgentCore.mockResolvedValueOnce({ id: "x", as: "steer" })
    await act(async () => { await result.current.sendMessage("more") })
    const steerId = steerAgentCore.mock.calls[0][3] as string
    act(() => { h.onSession.onEvent({ steer: { id: steerId, text: "more", state: "accepted" } }, { own: true }) })
    expect(queue(result.current.steerQueue)).toEqual(["waiting:more"])
    expect(result.current.messages.some((m) => m.steerId === steerId)).toBe(false)
    act(() => { h.onSession.onEvent({ steer: { id: steerId, state: "delivered", how: "turn" } }, { own: true }) })
    expect(result.current.steerQueue).toEqual([])
    expect(result.current.messages.find((m) => m.steerId === steerId)).toMatchObject({ role: "user", content: "more" })
    await act(async () => { run.finish!() })
  })
})

describe("useChatStream (Cloud) stop", () => {
  it("sends a cancel instead of stopping the runtime session", async () => {
    let release: (() => void) | undefined
    cancelAgentCore.mockImplementationOnce(() => new Promise((resolve) => { release = () => resolve("stopped") }))
    const { result } = renderStream()
    act(() => result.current.stopGeneration())
    expect(cancelAgentCore).toHaveBeenCalledWith("S1", "at")
    expect(result.current.stopping).toBe(true)
    await act(async () => { release!() })
    expect(result.current.stopping).toBe(false)
  })
})

describe("useChatStream (Cloud) resume", () => {
  it("cuts the history at the period's prompt and replays the work", async () => {
    const history: Message[] = [
      { role: "user", content: "earlier", toolUses: [] },
      { role: "assistant", content: "earlier reply", toolUses: [] },
    ]
    let finish: (() => void) | undefined
    resumeAgentCore.mockImplementationOnce((_sid: string, _tok: string, fromSeq: number, h: Record<string, (...a: unknown[]) => void> & { onSession: Handlers["onSession"] }) => {
      expect(fromSeq).toBe(0)
      h.onResumeAck({ working: true })
      h.onSession.onEvent({ work: { state: "busy" } }, { own: false })
      h.onSession.onEvent({ turn: { id: "p1", why: "prompt", text: "make it" } }, { own: false })
      h.onStreamUpdate("On it")
      return new Promise((resolve) => { finish = () => resolve({ working: true, completion: "On it" }) })
    })
    const { result } = renderStream()
    const cut = vi.fn(() => history)
    let done: Promise<boolean | undefined> | undefined
    act(() => { done = result.current.resume(cut) })
    expect(cut).toHaveBeenCalledWith("make it")
    expect(roles(result.current.messages)).toEqual(["user:earlier", "assistant:earlier reply", "user:make it", "assistant:On it"])
    expect(result.current.isLoading).toBe(true)
    await act(async () => { finish!(); await done })
    expect(result.current.isLoading).toBe(false)
  })

  it("shows the prompt this tab sent in an earlier run when the deck opens again", async () => {
    let finish: (() => void) | undefined
    resumeAgentCore.mockImplementationOnce((_sid: string, _tok: string, _from: number, h: Record<string, (...a: unknown[]) => void> & { onSession: Handlers["onSession"] }) => {
      h.onResumeAck({ working: true })
      h.onSession.onEvent({ turn: { id: "p1", why: "prompt", text: "make it" } }, { own: true })
      h.onStreamUpdate("On it")
      return new Promise((resolve) => { finish = () => resolve({ working: true, completion: "On it" }) })
    })
    const { result } = renderStream()
    let done: Promise<boolean | undefined> | undefined
    act(() => { done = result.current.resume(() => []) })
    expect(roles(result.current.messages)).toEqual(["user:make it", "assistant:On it"])
    await act(async () => { finish!(); await done })
  })

  it("sends a message typed while the resume connects as a steer once the session is known to work", async () => {
    let ack: (() => void) | undefined
    resumeAgentCore.mockImplementationOnce((_sid: string, _tok: string, _from: number, h: Record<string, (...a: unknown[]) => void>) =>
      new Promise((resolve) => { ack = () => h.onResumeAck({ working: true }); void resolve }))
    steerAgentCore.mockResolvedValueOnce({ id: "x", as: "steer" })
    const { result } = renderStream()
    act(() => { void result.current.resume(() => []) })
    let sent: Promise<boolean> | undefined
    act(() => { sent = result.current.sendMessage("use blue") })
    expect(steerAgentCore).not.toHaveBeenCalled()
    expect(invokeAgentCore).not.toHaveBeenCalled()
    await act(async () => { ack!() })
    await act(async () => { await sent })
    expect(steerAgentCore).toHaveBeenCalledWith("S1", "use blue", "at", expect.any(String))
    expect(invokeAgentCore).not.toHaveBeenCalled()
  })

  it("sends a message typed while the resume connects as a prompt when the session is idle", async () => {
    let end: (() => void) | undefined
    resumeAgentCore.mockImplementationOnce((_sid: string, _tok: string, _from: number, h: Record<string, (...a: unknown[]) => void>) =>
      new Promise((resolve) => { end = () => { h.onResumeAck({ working: false }); resolve({ working: false, completion: "" }) } }))
    const run = captureInvoke()
    const { result } = renderStream()
    act(() => { void result.current.resume(() => []) })
    let sent: Promise<boolean> | undefined
    act(() => { sent = result.current.sendMessage("hello") })
    expect(invokeAgentCore).not.toHaveBeenCalled()
    await act(async () => { end!() })
    expect(invokeAgentCore).toHaveBeenCalledTimes(1)
    expect(invokeAgentCore.mock.calls[0][0]).toBe("hello")
    expect(roles(result.current.messages)).toEqual(["user:hello", "assistant:"])
    await act(async () => { run.finish!(); await sent })
    expect(steerAgentCore).not.toHaveBeenCalled()
  })
})

describe("useChatStream (Cloud) run token", () => {
  it("starts a run with the current token while it has 45 minutes or more left", async () => {
    oidc.user = { ...oidc.user, expires_in: 45 * 60 }
    const run = captureInvoke()
    const { result } = renderStream()
    let sent: Promise<boolean> | undefined
    act(() => { sent = result.current.sendMessage("hello") })
    expect(invokeAgentCore.mock.calls[0][3]).toBe("at")
    expect(userManager.signinSilent).not.toHaveBeenCalled()
    await act(async () => { run.finish!(); await sent })
  })

  it("renews a token with less than 45 minutes left before the run starts", async () => {
    oidc.user = { ...oidc.user, expires_in: 11 * 60 }
    userManager.signinSilent.mockResolvedValueOnce({ access_token: "renewed" })
    const run = captureInvoke()
    const { result } = renderStream()
    let sent: Promise<boolean> | undefined
    await act(async () => { sent = result.current.sendMessage("hello") })
    expect(userManager.signinSilent).toHaveBeenCalledTimes(1)
    expect(invokeAgentCore).toHaveBeenCalledTimes(1)
    expect(invokeAgentCore.mock.calls[0][3]).toBe("renewed")
    await act(async () => { run.finish!(); await sent })
  })

  it("starts with the current token when the renewal fails", async () => {
    const warn = vi.spyOn(console, "warn").mockImplementation(() => {})
    oidc.user = { ...oidc.user, expires_in: 60 }
    userManager.signinSilent.mockRejectedValueOnce(new Error("login_required"))
    const run = captureInvoke()
    const { result } = renderStream()
    let sent: Promise<boolean> | undefined
    await act(async () => { sent = result.current.sendMessage("hello") })
    expect(invokeAgentCore.mock.calls[0][3]).toBe("at")
    await act(async () => { run.finish!(); await sent })
    warn.mockRestore()
  })
})
