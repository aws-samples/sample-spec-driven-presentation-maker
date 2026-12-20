// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * The deck chat and the comments (Local mode): comments are sent from the deck's tray, never
 * from the chat. The chat sends what is typed, even inside a comment tool's provider with
 * comments waiting, and has no draft bar or "Request changes"; above its input it counts the
 * comments not sent yet, and pressing the count calls back (the page shows the tray).
 */

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { act, fireEvent, screen, waitFor } from "@testing-library/react"
import { renderWithIntl } from "@/test/renderWithIntl"

const { invokeAgentCore, createReview, getChatHistory } = vi.hoisted(() => ({
  invokeAgentCore: vi.fn(),
  createReview: vi.fn(),
  getChatHistory: vi.fn(),
}))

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
  createReview,
  getChatHistory,
  patchDeck: vi.fn(),
  batchGetSlidePreviewUrls: vi.fn(async () => new Map()),
  fetchStyles: vi.fn(async () => []),
  fetchTemplates: vi.fn(async () => []),
  listPromptPresets: vi.fn(async () => []),
}))
vi.mock("@/services/kiroSessionsService", () => ({ forkKiroSession: vi.fn(), listKiroSessions: vi.fn(async () => ({ recent: [] })) }))

import { ChatPanel } from "./ChatPanel"
import { ReviewProvider, useReview, type ReviewContextValue } from "@/deck-surface"
import { surfaceStorage } from "@/lib/surfaceStorage"

let api: ReviewContextValue
const setApi = (value: ReviewContextValue | null) => { api = value as ReviewContextValue }
function Capture() {
  setApi(useReview())
  return null
}

const fetchMock = vi.fn<(...args: unknown[]) => Promise<Response>>(async () => new Response("{}", { headers: { "content-type": "application/json" } }))
const textbox = () => screen.getByRole("textbox", { name: "Chat message input" }) as HTMLTextAreaElement

async function renderPanel(props: Partial<React.ComponentProps<typeof ChatPanel>> = {}) {
  const view = renderWithIntl(
    // A provider with comments around the chat: the chat still does not send them.
    <ReviewProvider
      deckId="d1" slugs={["intro"]} enabled agentBusy={false}
      createRequest={(submission) => createReview("d1", submission, "tok")} storage={surfaceStorage}
    >
      <Capture />
      <ChatPanel deckId="d1" {...props} />
    </ReviewProvider>,
  )
  await waitFor(() => expect(getChatHistory).toHaveBeenCalled())
  return view
}

describe("the deck chat and the comments", () => {
  beforeEach(() => {
    localStorage.clear()
    vi.clearAllMocks()
    vi.stubGlobal("fetch", fetchMock)
    Element.prototype.scrollIntoView = vi.fn()
    getChatHistory.mockResolvedValue({ messages: [], truncated: false })
    invokeAgentCore.mockResolvedValue(undefined)
  })
  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it("sends what is typed, not the comments, and has no draft bar or Request changes", async () => {
    const { container } = await renderPanel({ unsentComments: 1, onShowComments: () => {} })
    act(() => { api.addFrame("intro", [10, 20, 300, 200]) })
    act(() => { api.setEditorText("bigger"); api.closeEditor(true) })
    expect(container.querySelector("[data-review-draft-bar]")).toBeNull()
    expect(screen.queryByRole("button", { name: "Request changes" })).toBeNull()

    fireEvent.change(textbox(), { target: { value: "hello" } })
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Send message" })) })
    await waitFor(() => expect(invokeAgentCore).toHaveBeenCalled())
    expect(invokeAgentCore.mock.calls[0][0]).toBe("hello")
    expect(createReview).not.toHaveBeenCalled()
    expect(api.drafts.map((d) => d.text)).toEqual(["bigger"])
  })

  it("counts the comments not sent above the input, and the count calls back", async () => {
    const onShowComments = vi.fn()
    const { rerender } = await renderPanel({ unsentComments: 2, onShowComments })
    const count = screen.getByRole("button", { name: "2 unsent comments" })
    fireEvent.click(count)
    expect(onShowComments).toHaveBeenCalledTimes(1)
    rerender(
      <ReviewProvider deckId="d1" slugs={["intro"]} enabled agentBusy={false} storage={surfaceStorage}>
        <ChatPanel deckId="d1" unsentComments={0} onShowComments={onShowComments} />
      </ReviewProvider>,
    )
    expect(screen.queryByRole("button", { name: /unsent comment/ })).toBeNull()
  })

  it("has no count without a place to show the comments", async () => {
    await renderPanel({ unsentComments: 3 })
    expect(screen.queryByRole("button", { name: /unsent comment/ })).toBeNull()
  })
})
