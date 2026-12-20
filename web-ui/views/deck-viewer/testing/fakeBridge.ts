// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * A bridge.js for the view's tests, put on `window.sdpmBridge`: the same members, `ready` a
 * promise the test settles, the listeners kept so the test can call them, and every tool call
 * answered from `answers` and recorded.
 */

import { vi } from "vitest"
import type { Bridge } from "../host"

type Result = { isError?: boolean; content?: { type?: string; text?: string }[]; structuredContent?: unknown }

export interface FakeBridge extends Bridge {
  resolveReady(answer?: { hostCapabilities?: Record<string, unknown> }): Promise<void>
  rejectReady(error: Error): Promise<void>
  toolInput(input: { arguments?: Record<string, unknown> }): void
  toolResult(result: Result): void
  hostContextChanged(): void
  /** `callTool` answers `app_action` with `answers[action]`: a payload, a result, or an Error (a refused request). */
  answers: Record<string, unknown>
  calls: { action: string; args: Record<string, unknown> }[]
  foldable: ReturnType<typeof vi.fn> & Bridge["foldable"]
  fullScreen: ReturnType<typeof vi.fn> & Bridge["fullScreen"]
  foldHandles: { set: ReturnType<typeof vi.fn>; refresh: ReturnType<typeof vi.fn> }[]
  fullHandles: { refresh: ReturnType<typeof vi.fn> }[]
  /** What `bridge.layout` reports, and the onChange it was given. */
  layoutNow: string
  layoutChange: ((layout: string) => void) | null
  hostLocale: string | null
}

const settle = () => new Promise<void>((resolve) => setTimeout(resolve, 0))

export function installFakeBridge(): FakeBridge {
  let resolve!: (v: unknown) => void
  let reject!: (e: unknown) => void
  const ready = new Promise<unknown>((res, rej) => { resolve = res; reject = rej })
  ready.catch(() => {})
  const inputs: ((input: { arguments?: Record<string, unknown> } | null) => void)[] = []
  const results: ((result: Result | null) => void)[] = []
  const contexts: ((context: unknown) => void)[] = []
  let languageChoice = "default"
  let theme = "default"

  const bridge: FakeBridge = {
    ready,
    hostCapabilities: {},
    answers: {},
    calls: [],
    foldHandles: [],
    fullHandles: [],
    layoutNow: "compact",
    layoutChange: null,
    hostLocale: null,
    async resolveReady(answer = { hostCapabilities: { serverTools: {} } }) {
      bridge.hostCapabilities = answer.hostCapabilities ?? {}
      resolve(answer)
      await settle()
    },
    async rejectReady(error) {
      reject(error)
      await settle()
    },
    toolInput: (input) => inputs.forEach((fn) => fn(input)),
    toolResult: (result) => results.forEach((fn) => fn(result)),
    hostContextChanged: () => contexts.forEach((fn) => fn({})),
    callTool: vi.fn(async (_name: string, args: Record<string, unknown>) => {
      const { action, ...rest } = args
      bridge.calls.push({ action: action as string, args: rest })
      const answer = bridge.answers[action as string]
      if (answer instanceof Error) throw answer
      if (answer && typeof answer === "object" && ("isError" in answer || "structuredContent" in answer || "content" in answer)) return answer as Result
      return { content: [{ type: "text", text: String(action) }], structuredContent: answer }
    }),
    sendMessage: vi.fn(async () => ({})),
    onToolInput: (fn) => { inputs.push(fn) },
    onToolResult: (fn) => { results.push(fn) },
    onHostContext: (fn) => { contexts.push(fn) },
    setLanguage: (choice) => { languageChoice = choice === "en" || choice === "ja" ? choice : "default"; return bridge.language() },
    language: () => (languageChoice !== "default" ? languageChoice : bridge.hostLocale?.startsWith("ja") ? "ja" : "en"),
    languageChoice: () => languageChoice,
    setTheme: (choice) => { theme = choice === "dark" || choice === "light" ? choice : "default"; return theme },
    theme: () => theme,
    foldable: vi.fn((root: HTMLElement, button: HTMLElement, say: (folded: boolean) => void) => {
      const apply = (on: boolean) => { root.dataset.folded = String(on); say(on) }
      const handle = { set: vi.fn(apply), folded: () => root.dataset.folded === "true", refresh: vi.fn(() => apply(handle.folded())) }
      button.onclick = () => apply(!handle.folded())
      apply(false)
      bridge.foldHandles.push(handle)
      return handle
    }) as FakeBridge["foldable"],
    fullScreen: vi.fn((_root: HTMLElement, _button: HTMLElement, say: (full: boolean) => void) => {
      const handle = { refresh: vi.fn(() => say(false)) }
      bridge.fullHandles.push(handle)
      return handle
    }) as FakeBridge["fullScreen"],
    layout: (root, onChange) => {
      bridge.layoutChange = (next) => { root.dataset.layout = next; onChange(next) }
      root.dataset.layout = bridge.layoutNow
      return { layout: () => root.dataset.layout }
    },
    reportSize: vi.fn(),
  }
  window.sdpmBridge = bridge
  return bridge
}
