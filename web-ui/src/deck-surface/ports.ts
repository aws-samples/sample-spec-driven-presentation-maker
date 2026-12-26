// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * The ports of the deck surface: every function and value through which the surface talks to
 * what is outside it (the Web UI's deck page, the MCP Apps deck viewer).
 *
 * The surface owns what a reader sees and does. The outer part reads the deck and passes the
 * result (`DeckRead`) together with the ports it can serve; the surface calls them. A function
 * whose port is not passed is not shown. The surface and the outer part both import these
 * types from here; nothing in the surface imports the outer part.
 *
 * `ReviewSubmission` and `ReviewComment` are defined in `comments/limits.ts`, a file without
 * React that server code may import, and re-exported here.
 */

import type { ReactNode } from "react"
import type { ReviewComment, ReviewSubmission } from "@/deck-surface/comments/limits"

export type { ReviewComment, ReviewSubmission }

export type SurfaceTab = "brief" | "artDirection" | "outline" | "slides"

export interface DeckSurfaceProps {
  /** The deck as the outer part read it. */
  read: DeckRead
  ports: DeckPorts
  placement: Placement
  /** What the agent is doing; left out, the surface does not know. */
  agent?: AgentState
  /** The first tab; left out, the surface decides from the first snapshot. */
  initialTab?: SurfaceTab
  /** A slide to show, asked from outside; each `seq` takes effect once. */
  reveal?: { slug: string; seq: number }
  /** Called once when the surface has handled that `seq` (moved there, or dropped an unknown slug). */
  onRevealed?(seq: number): void
  /** Where the outer part's own controls go (the right end of the header). */
  headerSlot?: ReactNode
  onState?(state: SurfaceState): void
  /** A tab was pressed while the surface is collapsed. */
  onExpandRequest?(): void
}

/**
 * How the surface is placed. `fill`: the parent decides the height. `content`: the content
 * does; the outer part says whether the frame is wide enough to read as a page (`wide`) and
 * whether only the header row is drawn (`collapsed`). `active: false` means not on screen.
 */
export type Placement =
  | { height: "fill"; active?: boolean }
  | { height: "content"; wide: boolean; collapsed?: boolean; active?: boolean }

export interface AgentState { busy: boolean; phase: SurfaceTab | null }

export interface SurfaceState {
  /** null until the first tab is decided. */
  tab: SurfaceTab | null
  slide: string | null
  unsentComments: number
  outlineDirty: boolean
  dragging: boolean
}

export interface DeckSurfaceHandle {
  /** Go to the Slides tab and open the tray. */
  showComments(): void
}

/* ── What was read ── */

export type DeckRead =
  /** No deck yet (one is about to be made). */
  | { status: "empty" }
  | { status: "loading" }
  /** Nothing can be shown yet. */
  | { status: "failed"; message: string; retry?(): void }
  /** The deck can be shown; `problem` is trouble with the reading going on now. */
  | { status: "ready"; deck: DeckSnapshot; problem?: ReadProblem }

export interface ReadProblem { kind: "stale" | "stopped"; message: string; retry?(): void }

export interface DeckSnapshot {
  deckId: string
  /** null: the surface shows the last part of `location`. */
  title: string | null
  location: string | null
  /** The owner's name when the deck is someone else's. */
  owner: string | null
  format: "pptx" | "html"
  /** The unit of a comment's coordinates (`slideSize` of deck.json). */
  slideSize: { width: number; height: number }
  /** The shape that is drawn, when it differs from `slideSize`. */
  slideShape: { width: number; height: number } | null
  brief: string | null
  outline: string | null
  /** A stamp of the art direction; its content comes from `loadArtDirection`. */
  artDirection: string | null
  template: string | null
  /** In the outline's order. */
  slides: SlideStamp[]
  check: SpecCheck | null
  previewEnvironment: PreviewEnvironment | null
  scriptWarnings: ScriptWarning[]
  /** Where an HTML deck plays, and a stamp of its build: the frame reloads only when the stamp changes. */
  htmlDeck: { playerSrc: string; build: string } | null
}

/** `built`: whether the slide's file exists (null when unknown). `stamp`: the preview's stamp; a change reloads it. */
export interface SlideStamp {
  slug: string
  built: boolean | null
  stamp: string | null
  /** The Web UI passes null for a slide without notes. Hosts without notes support omit this field. */
  notes?: string | null
}
export interface SpecCheck { ok: boolean; errors: string[]; warnings: string[]; slugs: string[] }
export interface PreviewEnvironment { status: "unavailable"; missing: string[]; install: string; note?: string }
export interface ScriptWarning { slug: string; kinds: ("navigation" | "popup" | "external-url" | "webrtc")[] }

export type SlideContent =
  | { kind: "svg"; stamp: string; viewBox: string; bgFill: string; bgSvg: string | null; defs: string; parts: SvgPart[]; blocks: BlockBox[] }
  /** `src` is a data: URL or a URL; drawn as an image. */
  | { kind: "image"; stamp: string; src: string }
  /** The still preview of one slide of an HTML deck. */
  | { kind: "frame"; stamp: string; src: string }
  | { kind: "none"; reason: "not-built" | "no-preview" | "unavailable" }

export interface SvgPart {
  svg: string
  /** The compose class: which agent's part it is. */
  cls: string | null
  /** In viewBox units. */
  bbox: { x: number; y: number; w: number; h: number } | null
  changed: boolean
  /** The part's character count (paces the drawing). */
  chars: number
}

/** Fractions of the slide, 0 to 1. */
export interface BlockBox { x: number; y: number; width: number; height: number }
export type SlideBlock = BlockBox & ({ src: string } | { srcDoc: string })
export interface BlocksChanged { changed: true }

export type ArtDirection =
  | { kind: "slides"; stamp: string; parts: StyleParts }
  /** The older form (art-direction.md). */
  | { kind: "markdown"; stamp: string; text: string }
  | { kind: "none" }

/** A document without slide marks is whole in `slides[0]`. */
export interface StyleParts { head: string; prelude: string; slides: string[] }
/** `cover`: the cover as one document, when the outer part has it with the list. */
export interface StyleSummary { name: string; description: string; kind: "builtin" | "org" | "user"; cover?: string }
export interface TemplateSummary { name: string; description: string; kind: "builtin" | "org" | "user" }

/** Where the player of an HTML deck is (reveal.js state). */
export interface RevealState { indexh: number; indexv: number; indexf?: number }
export interface SpeakerLive { state: RevealState | null; notes: string; next(): void; prev(): void }

/** `display`: the short form shown in the chat. */
export interface ChatMessage { text: string; display?: string }
/**
 * `sent`: in the chat, and the agent's turn began (its result is not waited for). `handed`:
 * passed to the host's input, not yet sent. `inserted`: put into the input as text.
 */
export type Delivery = "sent" | "handed" | "inserted"

/* ── The ports ── */

/**
 * The surface calls; the outer part implements. A promise rejects with an `Error` whose
 * `message` a person can read. `tellChat`, `chooseStyle` and `chooseTemplate` resolve when
 * the message is handed over, never at the end of the agent's turn.
 */
export interface DeckPorts {
  // read
  loadSlide(slug: string, stamp: string): Promise<SlideContent>
  /** `changed`: the documents did not arrive as the server sent them (a host rewrote them on the way); the picture stays. */
  loadBlocks?(slug: string, stamp: string): Promise<SlideBlock[] | BlocksChanged>
  loadArtDirection?(stamp: string): Promise<ArtDirection>
  listStyles?(): Promise<StyleSummary[]>
  loadStyle?(name: string): Promise<StyleParts>
  listTemplates?(): Promise<TemplateSummary[]>
  // send
  submitComments?(submission: ReviewSubmission): Promise<{ id: string; message: string }>
  // save
  saveOutline?(text: string, base: string): Promise<{ replaced: boolean }>
  storage?: SurfaceStorage
  // tell the chat
  tellChat?(message: ChatMessage, options?: TellChatOptions): Promise<Delivery>
  chooseStyle?(name: string): Promise<Delivery>
  chooseTemplate?(name: string): Promise<Delivery>
  // open
  operations?: DeckOperations
  openLink?(url: string): void
  /** The speaker view of an HTML deck (another window). */
  speaker?: SpeakerPort
}

export interface SpeakerPort {
  /** Opens the window, or brings it forward; throws an `Error` when it cannot. */
  open(live: SpeakerLive): void
  update(live: SpeakerLive): void
  close(): void
}

/**
 * `onTurnFailed`: called once when, after `sent`, the outer part learns that the turn this
 * message began ended in failure (a turn the reader stopped did not fail).
 */
export interface TellChatOptions { onTurnFailed?(): void }

/** Never throws. `set(key, null)` removes the key. */
export interface SurfaceStorage { get(key: string): string | null; set(key: string, value: string | null): void }

export interface DeckOperations {
  /** The file that was made (output.pptx / output.html). */
  openFile?: Operation
  openFolder?: Operation
  downloads?: (Operation & { id: "pptx" | "pptx-without-notes" | "html" })[]
  present?: Operation
  printPdf?: Operation
}
export interface Operation { enabled: boolean; run(): Promise<void> }
