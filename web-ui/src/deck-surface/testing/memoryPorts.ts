// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * Ports for tests: everything in memory, every call recorded.
 *
 * The surface is one piece of code; what differs between the places it is drawn is the set of
 * ports it is given. A test of a surface component runs against both sets
 * (`describe.each(PORT_SETS)`):
 *
 * - `memoryPorts.webui()`: every port, `tellChat` resolves `sent`, a storage, an agent state.
 * - `memoryPorts.view()`: what the deck viewer passes for a deck the caller may write to
 *   (views/deck-viewer/ports.ts `viewPorts`) — no storage, no agent state, no `openLink`, no
 *   downloads, no speaker; `tellChat`, `chooseStyle` and `chooseTemplate` resolve `handed`.
 *
 * `tellChat` can be held back (`holdTellChat()` returns the function that lets it resolve),
 * made to refuse (`refuseTellChat(message)`; `refuseSaveOutline(message)` does the same for a save), and its turn failed afterwards (`failTurn()`).
 */

import type {
  AgentState, ChatMessage, DeckPorts, Delivery, Operation, ReviewSubmission, SlideContent, SurfaceStorage, TellChatOptions,
} from "@/deck-surface/ports"
import { memoryStorage } from "@/deck-surface/state/storage"

export interface MemoryPorts {
  /** Which set this is. */
  name: "webui" | "view"
  ports: DeckPorts
  /** What the outer part would pass as `agent`; undefined where it cannot know. */
  agent: AgentState | undefined
  /** The storage behind `ports.storage`; undefined where there is none. */
  storage: SurfaceStorage | undefined
  /** Every port call in order: the port's name and its arguments. */
  calls: { port: string; args: unknown[] }[]
  /** The submissions `submitComments` received. */
  submissions: ReviewSubmission[]
  /** The messages `tellChat` received. */
  told: ChatMessage[]
  /** What `loadSlide` resolves for a slug (default: no preview). */
  slides: Map<string, SlideContent>
  /** The next `submitComments` rejects with this message. */
  refuseSubmit(message: string): void
  /** The next `saveOutline` rejects with this message. */
  refuseSaveOutline(message: string): void
  /** The next `tellChat` rejects with this message (the chat refused it before taking it). */
  refuseTellChat(message: string): void
  /** `tellChat` calls wait from now on; the returned function lets them resolve. */
  holdTellChat(): () => void
  /** The turn the last `tellChat` began ended in failure: calls its `onTurnFailed` once. */
  failTurn(): void
}

function build(name: MemoryPorts["name"]): MemoryPorts {
  const webui = name === "webui"
  const calls: MemoryPorts["calls"] = []
  const submissions: ReviewSubmission[] = []
  const told: ChatMessage[] = []
  const slides = new Map<string, SlideContent>()
  const storage = webui ? memoryStorage() : undefined
  const delivery: Delivery = webui ? "sent" : "handed"
  let submitRefusal: string | null = null
  let saveRefusal: string | null = null
  let tellRefusal: string | null = null
  let gate: Promise<void> | null = null
  let lastOptions: TellChatOptions | undefined
  let reviews = 0

  const record = (port: string, ...args: unknown[]) => { calls.push({ port, args }) }
  const operation = (port: string): Operation => ({ enabled: true, run: async () => { record(port) } })

  const ports: DeckPorts = {
    loadSlide: async (slug, stamp) => {
      record("loadSlide", slug, stamp)
      return slides.get(slug) ?? { kind: "none", reason: "no-preview" }
    },
    loadBlocks: async (slug, stamp) => { record("loadBlocks", slug, stamp); return [] },
    loadArtDirection: async (stamp) => { record("loadArtDirection", stamp); return { kind: "none" } },
    listStyles: async () => { record("listStyles"); return [] },
    loadStyle: async (styleName) => { record("loadStyle", styleName); return { head: "", prelude: "", slides: [] } },
    listTemplates: async () => { record("listTemplates"); return [] },
    submitComments: async (submission) => {
      record("submitComments", submission)
      if (submitRefusal !== null) {
        const message = submitRefusal
        submitRefusal = null
        throw new Error(message)
      }
      submissions.push(submission)
      const id = `20260101-000000-${String(++reviews).padStart(4, "0")}`
      return { id, message: `[review:${id}]` }
    },
    saveOutline: async (text, base) => {
      record("saveOutline", text, base)
      if (saveRefusal !== null) {
        const message = saveRefusal
        saveRefusal = null
        throw new Error(message)
      }
      return { replaced: false }
    },
    tellChat: async (message, options) => {
      record("tellChat", message)
      if (gate) await gate
      if (tellRefusal !== null) {
        const refusal = tellRefusal
        tellRefusal = null
        throw new Error(refusal)
      }
      told.push(message)
      lastOptions = options
      return delivery
    },
    chooseStyle: async (styleName) => { record("chooseStyle", styleName); return webui ? "inserted" : "handed" },
    chooseTemplate: async (templateName) => { record("chooseTemplate", templateName); return webui ? "inserted" : "handed" },
    operations: webui
      ? {
        openFile: operation("openFile"), openFolder: operation("openFolder"), present: operation("present"), printPdf: operation("printPdf"),
        downloads: [{ id: "pptx", ...operation("download:pptx") }, { id: "pptx-without-notes", ...operation("download:pptx-without-notes") }],
      }
      : { openFile: operation("openFile"), openFolder: operation("openFolder") },
    ...(webui ? { storage, openLink: (url: string) => { record("openLink", url) } } : {}),
  }

  return {
    name, ports, storage, calls, submissions, told, slides,
    agent: webui ? { busy: false, phase: null } : undefined,
    refuseSubmit: (message) => { submitRefusal = message },
    refuseSaveOutline: (message) => { saveRefusal = message },
    refuseTellChat: (message) => { tellRefusal = message },
    holdTellChat: () => {
      let release = () => {}
      gate = new Promise<void>((resolve) => { release = resolve })
      return () => { gate = null; release() }
    },
    failTurn: () => {
      const options = lastOptions
      lastOptions = undefined
      options?.onTurnFailed?.()
    },
  }
}

export const memoryPorts = {
  webui: (): MemoryPorts => build("webui"),
  view: (): MemoryPorts => build("view"),
}

/** Both sets, for `describe.each(PORT_SETS)("… ($name)", ({ make }) => …)`. */
export const PORT_SETS = [
  { name: "webui" as const, make: memoryPorts.webui },
  { name: "view" as const, make: memoryPorts.view },
]
