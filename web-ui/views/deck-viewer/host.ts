// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * The deck viewer's host: the one file that reads `window.sdpmBridge` (bridge.js, put into the
 * document by the server before this bundle runs). It is a store the React part reads
 * (`subscribe`, `getSnapshot`) and the calls it makes; nothing else in the view touches the
 * bridge (eslint.config.mjs, `deckViewerLayer`).
 *
 * It starts the way today's view does (design §2.6, "起動の流れ"): a listener each for the
 * tool's input and its result, registered at once (bridge.js hands either over again to a late
 * listener); the deck from the result, else from the input; the first tab from the result;
 * the first reading once the host has answered `ui/initialize`, the result has arrived without
 * an error and a deck is known. What fails before a reading is held as a kind and its reason,
 * so the words are made in the language of the moment (App.tsx).
 */

import type { SurfaceTab } from "@/deck-surface"
import { createFollow, type Clock } from "./follow"
import { BadAnswer, HostRefused, toViewDeck, viewChanged, type Call, type SendMessage, type ViewDeck } from "./ports"
import { isDeckPayload } from "./shapes"

interface ToolResult {
  isError?: boolean
  content?: { type?: string; text?: string }[]
  structuredContent?: unknown
}

interface Fold { set(on: boolean): void; folded(): boolean; refresh(): void }
interface FullScreen { refresh(): void }

/** The part of bridge.js this view uses. */
export interface Bridge {
  ready: Promise<unknown>
  hostCapabilities: { serverTools?: unknown }
  callTool(name: string, args: Record<string, unknown>): Promise<ToolResult | null | undefined>
  sendMessage(text: string): Promise<{ isError?: boolean } | null | undefined>
  onToolInput(fn: (input: { arguments?: Record<string, unknown> } | null) => void): void
  onToolResult(fn: (result: ToolResult | null) => void): void
  onHostContext(fn: (context: unknown) => void): void
  setLanguage(choice: string): string
  language(): string
  languageChoice(): string
  setTheme(choice: string): string
  theme(): string
  foldable(root: HTMLElement, button: HTMLElement, say: (folded: boolean) => void): Fold
  fullScreen(root: HTMLElement, button: HTMLElement, say: (full: boolean) => void): FullScreen
  layout(root: HTMLElement, onChange: (layout: string) => void): { layout(): string | undefined }
  reportSize(): void
}

declare global {
  interface Window { sdpmBridge?: Bridge }
}

export type Locale = "en" | "ja"
export type LanguageChoice = "default" | "en" | "ja"
export type ThemeChoice = "default" | "dark" | "light"

/** What can fail before the deck is shown, in the order one is said over another (design §2.6 step 6). */
export type FailureKind = "toolResult" | "couldNotStart" | "noDeckPassed" | "noToolCalls" | "loadFailed"
export interface Failure { kind: FailureKind; error: unknown; retry: boolean }

export type HostRead =
  | { status: "loading" }
  | { status: "failed"; failure: Failure }
  | { status: "ready"; deck: ViewDeck; problem: { kind: "stale" | "stopped"; error: unknown } | null }

export interface HostState {
  locale: Locale
  languageChoice: LanguageChoice
  themeChoice: ThemeChoice
  read: HostRead
  /** From the result of the tool that drew the view; undefined until it has arrived. */
  initialTab: SurfaceTab | undefined
  deckId: string | null
  /** The reload button: once the host has answered and a deck is known. */
  canReload: boolean
  full: boolean
  collapsed: boolean
  wide: boolean
  /** On screen: the document is visible and the view is in the host's viewport. */
  seen: boolean
}

export interface Host {
  subscribe(listener: () => void): () => void
  getSnapshot(): HostState
  call: Call
  sendMessage: SendMessage
  /** Read the deck again now; also the retry of every failure that has one. */
  reload(): void
  /** Open the view when folded (a tab of the surface was pressed). */
  expand(): void
  /** The following does not read while held (the reader drags a mark). */
  setHeld(held: boolean): void
  setLanguage(choice: LanguageChoice): void
  setTheme(choice: ThemeChoice): void
  /** The fold button's node: the bridge's helper is called once per node, never again for the same one. */
  bindFold(node: HTMLElement | null, say: (folded: boolean) => void): void
  bindFullScreen(node: HTMLElement | null, say: (full: boolean) => void): void
  reportSize(): void
}

export interface HostOptions { clock?: Clock }

const TABS: readonly SurfaceTab[] = ["slides", "brief", "artDirection", "outline"]

const REAL_CLOCK: Clock = {
  now: () => Date.now(),
  setTimeout: (fn, ms) => window.setTimeout(fn, ms),
  clearTimeout: (handle) => window.clearTimeout(handle as number),
}

function errorText(result: ToolResult | null | undefined): string {
  const first = (result?.content ?? [])[0]
  return (first && first.text) || "error"
}

/** A tool result's JSON, in today's view's order: `structuredContent.result` (the Remote server), `structuredContent`, the text. */
export function payload(result: ToolResult | null | undefined): Record<string, unknown> {
  const sc = result?.structuredContent as Record<string, unknown> | null | undefined
  try {
    if (sc && typeof sc.result === "string") return JSON.parse(sc.result)
    if (sc && typeof sc === "object") return sc
    const first = (result?.content ?? [])[0]
    if (first && first.type === "text" && first.text) return JSON.parse(first.text)
  } catch { /* not JSON */ }
  return {}
}

const toLocale = (language: string): Locale => (language === "ja" ? "ja" : "en")
const toLanguageChoice = (choice: string): LanguageChoice => (choice === "en" || choice === "ja" ? choice : "default")
const toThemeChoice = (choice: string): ThemeChoice => (choice === "dark" || choice === "light" ? choice : "default")
const message = (e: unknown) => (e instanceof Error ? e.message : String(e))

/** The host, or null when the document has no bridge or no `#root` (main.tsx says so). */
export function createHost({ clock = REAL_CLOCK }: HostOptions = {}): Host | null {
  const bridge = window.sdpmBridge
  const root = document.getElementById("root")
  if (!bridge || !root) return null

  const listeners = new Set<() => void>()
  // Start-up (design §2.6 steps 2-6).
  let resultArrived = false
  let resultError: Error | null = null
  let resultDeckId: string | null = null
  let inputDeckId: string | null = null
  let initialTab: SurfaceTab | undefined
  let ready: "waiting" | "ok" | "failed" = "waiting"
  let readyError: unknown = null
  let serverTools = false
  let pastError = false // the reader asked to read the deck after all: the tool's error no longer holds it back
  let started = false
  // Reading.
  let deck: ViewDeck | null = null
  let loadError: unknown = null
  let problem: { kind: "stale" | "stopped"; error: unknown } | null = null
  // Placement and settings.
  let locale = toLocale(bridge.language())
  let languageChoice = toLanguageChoice(bridge.languageChoice())
  let themeChoice = toThemeChoice(bridge.theme())
  let full = false
  let collapsed = false
  let wide = false
  let visible = document.visibilityState !== "hidden"
  let intersecting = true
  let seen = visible
  let foldNode: HTMLElement | null = null
  let fold: Fold | null = null
  let fullNode: HTMLElement | null = null
  let fullScreen: FullScreen | null = null
  let state: HostState

  const deckId = () => resultDeckId ?? inputDeckId

  function failure(): Failure | null {
    const id = deckId()
    // Its retry reads the deck, which waits for the host's answer to ui/initialize: none once that failed.
    if (resultError && !pastError) return { kind: "toolResult", error: resultError, retry: id !== null && ready !== "failed" }
    if (ready === "failed") return { kind: "couldNotStart", error: readyError, retry: false }
    if (ready === "ok" && resultArrived && id === null) return { kind: "noDeckPassed", error: null, retry: false }
    if (ready === "ok" && !serverTools) return { kind: "noToolCalls", error: null, retry: false }
    if (!deck && loadError !== null) return { kind: "loadFailed", error: loadError, retry: true }
    return null
  }

  function snapshot(): HostState {
    const failed = failure()
    const read: HostRead = failed ? { status: "failed", failure: failed }
      : deck ? { status: "ready", deck, problem }
        : { status: "loading" }
    return {
      locale, languageChoice, themeChoice, read, initialTab, deckId: deckId(),
      canReload: ready === "ok" && deckId() !== null, full, collapsed, wide, seen,
    }
  }

  function emit() {
    state = snapshot()
    for (const listener of listeners) listener()
  }

  const call: Call = (action, args) => bridge.callTool("app_action", { action, ...args }).then((result) => {
    if (!result || result.isError || result.structuredContent === undefined || result.structuredContent === null) {
      throw new Error(errorText(result))
    }
    return payload(result)
  }, (e: unknown) => {
    throw new HostRefused(message(e))
  })

  const follow = createFollow<ViewDeck>({
    read: async () => {
      const answer = await call("deck", { deck_id: deckId() })
      if (!isDeckPayload(answer)) throw new BadAnswer()
      return toViewDeck(answer)
    },
    changed: viewChanged,
    clock,
    // A later reading that changes only `writable` or `open` keeps the deck shown (design D14):
    // the read stays `ready`, and only the ports App.tsx makes from it are new.
    onRead: (value) => { deck = value; loadError = null; emit() },
    onProblem: (p) => {
      if (p === null) { problem = null; loadError = null }
      else if (p.kind === "failed") loadError = p.error
      else problem = { kind: p.kind, error: p.error }
      emit()
    },
  })

  function maybeStart() {
    if (started || ready !== "ok" || !serverTools || !resultArrived || (resultError && !pastError) || deckId() === null) return
    started = true
    follow.start()
  }

  function setLocale(next: Locale) {
    if (next === locale) return
    locale = next
    document.documentElement.lang = locale
    fold?.refresh()
    fullScreen?.refresh()
  }

  function updateSeen() {
    const now = visible && intersecting
    if (now === seen) return
    seen = now
    follow.setSeen(now)
    emit()
  }

  bridge.onToolInput((input) => {
    const id = input?.arguments?.deck_id
    if (inputDeckId !== null || typeof id !== "string" || !id) return
    inputDeckId = id
    maybeStart()
    emit()
  })

  // The result of the tool that drew the view; one the host sends again later starts nothing new.
  bridge.onToolResult((result) => {
    if (resultArrived) return
    resultArrived = true
    if (result?.isError) {
      resultError = new Error(errorText(result))
      initialTab = "outline"
    } else {
      const p = payload(result)
      if (typeof p.deck_id === "string" && p.deck_id) resultDeckId = p.deck_id
      initialTab = TABS.includes(p.tab as SurfaceTab) ? (p.tab as SurfaceTab) : "outline"
    }
    maybeStart()
    emit()
  })

  bridge.ready.then(() => {
    ready = "ok"
    serverTools = Boolean(bridge.hostCapabilities?.serverTools)
    // Whether the host offers full screen, and its display mode, are known from its answer on.
    fold?.refresh()
    fullScreen?.refresh()
    if (languageChoice === "default") setLocale(toLocale(bridge.language()))
    maybeStart()
    emit()
  }, (e: unknown) => {
    ready = "failed"
    readyError = e
    emit()
  })

  // "Default" is the host's language, which may change with its context.
  bridge.onHostContext(() => {
    if (languageChoice !== "default" || toLocale(bridge.language()) === locale) return
    setLocale(toLocale(bridge.language()))
    emit()
  })

  if (!seen) follow.setSeen(false)
  document.addEventListener("visibilitychange", () => {
    visible = document.visibilityState !== "hidden"
    updateSeen()
  })
  if (typeof IntersectionObserver === "function") {
    new IntersectionObserver((entries) => {
      intersecting = entries[entries.length - 1].isIntersecting
      updateSeen()
    }).observe(root)
  }

  document.documentElement.lang = locale
  const layout = bridge.layout(root, (next) => {
    wide = next === "wide"
    emit()
  })
  wide = layout.layout() === "wide"
  state = snapshot()

  return {
    subscribe(listener) {
      listeners.add(listener)
      return () => { listeners.delete(listener) }
    },
    getSnapshot: () => state,
    call,
    sendMessage: (text) => bridge.sendMessage(text),
    reload() {
      if (deckId() === null) return
      pastError = true
      // With no deck on screen, the read is loading again until the host answers (as the old view does).
      if (!deck) loadError = null
      if (started) follow.reload()
      else maybeStart()
      emit()
    },
    expand() { fold?.set(false) },
    setHeld(held) { follow.setHeld(held) },
    setLanguage(choice) {
      bridge.setLanguage(choice)
      languageChoice = toLanguageChoice(bridge.languageChoice())
      setLocale(toLocale(bridge.language()))
      emit()
    },
    setTheme(choice) {
      themeChoice = toThemeChoice(bridge.setTheme(choice))
      emit()
    },
    bindFold(node, say) {
      if (!node || node === foldNode) return
      foldNode = node
      // The helper opens the view as it starts (apply(false)): put back the state the view is in.
      const was = collapsed
      fold = bridge.foldable(root, node, (on) => {
        if (on !== collapsed) { collapsed = on; emit() }
        say(on)
      })
      fold.set(was)
    },
    bindFullScreen(node, say) {
      if (!node || node === fullNode) return
      fullNode = node
      fullScreen = bridge.fullScreen(root, node, (on) => {
        if (on !== full) { full = on; emit() }
        say(on)
      })
      // The helper hides the button only when it syncs: before the host's answer it cannot show it.
      fullScreen.refresh()
    },
    reportSize: () => bridge.reportSize(),
  }
}
