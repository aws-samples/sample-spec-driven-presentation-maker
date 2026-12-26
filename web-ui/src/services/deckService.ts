// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * Deck API Service — REST client for deck list and detail endpoints.
 *
 * Loads API base URL from aws-exports.json (apiBaseUrl).
 * All requests require a Cognito ID token for authorization.
 */

import { IS_LOCAL } from "@/lib/mode"
import { loadRuntimeConfig } from "@/lib/runtimeConfig"
import type { SessionOrigin } from "@/lib/local/kiro-sessions.types"
import type { ReviewSubmission } from "@/lib/review/schema"
import type { PromptPreset, PromptPresetInput } from "@/lib/promptPresets"

export interface DeckSummary {
  deckId: string
  name: string
  slideCount: number
  updatedAt: string
  thumbnailUrl: string | null
  owner?: string
  visibility?: "public" | "private"
  /** A built PPTX exists; download it with downloadDeckPptx (the list carries no URL). */
  hasPptx?: boolean
  /** How the stored PPTX holds its speaker notes; "markdown" = they are in a separate file,
   *  so there is no download with notes. Missing means "pptx". */
  speakerNotes?: "pptx" | "markdown"
}

export interface SlidePreview {
  notes?: string
  slug: string
  previewUrl: string | null
  composeUrl?: string | null
  /** Documents of the HTML blocks in the compose payload's `blocks`, in the same order
   *  (PPTX decks). Run in a sandboxed iframe over each block's box. */
  blockUrls?: (string | null)[]
  updatedAt: string
}

export interface SpecFiles {
  brief: string | null
  outline: string | null
  artDirection: string | null
}

export interface DeckDetail {
  deckId: string
  name: string
  slideOrder: string[]
  slides: SlidePreview[]
  /** Confirmed template from deck.json (e.g. "corporate.pptx"), null when unconfirmed. */
  template?: string | null
  defsUrl?: string | null
  pptxUrl: string | null
  specs?: SpecFiles | null
  updatedAt: string
  chatSessionId?: string
  sessionOrigin?: SessionOrigin
  visibility?: "public" | "private"
  isOwner?: boolean
  role?: "owner" | "viewer"
  ownerAlias?: string
  /** deck.json `outputFormat`; PPTX responses omit it, so a missing value means "pptx". */
  outputFormat?: "pptx" | "html"
  /** HTML decks: in-app view URL of output.html (cloud: 15-minute presigned URL), null until built. */
  htmlUrl?: string | null
  /** Canvas size in slide px from deck.json (default 1920x1080); every deck. */
  slideSize?: { width: number; height: number }
  /** HTML decks: slides whose script can send data outside the deck (static check). */
  scriptWarnings?: ScriptWarning[]
  /** PPTX decks: how the stored PPTX holds its speaker notes (see DeckSummary.speakerNotes). */
  speakerNotes?: "pptx" | "markdown"
}

/** How a slide script can reach outside an HTML deck (static check `script-external`). */
export type ScriptWarningKind = "navigation" | "popup" | "external-url" | "webrtc"

export interface ScriptWarning {
  slug: string
  kinds: ScriptWarningKind[]
}

/** Start a browser download of `url` without leaving the page (the response's Content-Disposition names the file). */
function startDownload(url: string): void {
  const link = document.createElement("a")
  link.href = url
  link.download = ""
  link.rel = "noopener"
  document.body.appendChild(link)
  link.click()
  link.remove()
}

/**
 * Download a deck's built PPTX, saved as `<deck title>.pptx`.
 * Cloud: asks GET /decks/{id}/pptx for a 15-minute presigned URL; Local: the file route itself.
 * `withNotes: false` downloads a copy without speaker notes (`?notes=without`).
 *
 * @throws Error when the deck is not readable or has no PPTX (cloud)
 */
export async function downloadDeckPptx(
  deckId: string,
  idToken: string,
  { withNotes = true }: { withNotes?: boolean } = {},
): Promise<void> {
  const path = `decks/${encodeURIComponent(deckId)}/pptx${withNotes ? "" : "?notes=without"}`
  if (IS_LOCAL) {
    startDownload(`/api/${path}`)
    return
  }
  const base = await getApiBaseUrl()
  const response = await fetch(`${base}${path}`, {
    headers: { Authorization: `Bearer ${idToken}` },
  })
  if (!response.ok) throw new Error(`Failed to get PPTX URL: ${response.status}`)
  const data = (await response.json()) as { url?: string }
  if (!data.url) throw new Error("No PPTX URL returned")
  startDownload(data.url)
}

/** Why an HTML deck URL is requested: Present / PDF (inline, 4 hours) or Download (attachment). */
export type HtmlUrlPurpose = "print" | "download"

/** Session-level cache for slide preview presigned URLs. */
const previewUrlCache = new Map<string, string | null>()

/**
 * Load the API base URL from aws-exports.json.
 * Reuses apiBaseUrl from aws-exports.json (e.g. https://xxx.execute-api.../prod/).
 *
 * @returns Base URL string ending with /
 */
export async function getApiBaseUrl(): Promise<string> {
  if (IS_LOCAL) return "/api/"
  const config = await loadRuntimeConfig()
  return config.apiBaseUrl || ""
}

/**
 * Fetch all decks for the authenticated user.
 *
 * @param idToken - Cognito ID token for API Gateway authorization
 * @returns Array of deck summaries with thumbnail presigned URLs
 */
export async function listDecks(idToken: string): Promise<{ decks: DeckSummary[]; favoriteIds: string[] }> {
  if (IS_LOCAL) {
    const response = await fetch("/api/decks")
    if (!response.ok) throw new Error(`Failed to list decks: ${response.status}`)
    return response.json()
  }
  const base = await getApiBaseUrl()
  const response = await fetch(`${base}decks`, {
    headers: { Authorization: `Bearer ${idToken}` },
  })

  if (!response.ok) {
    throw new Error(`Failed to list decks: ${response.status}`)
  }

  const data = await response.json()
  return { decks: data.decks, favoriteIds: data.favoriteIds || [] }
}

/**
 * Fetch deck details with presigned URLs for all slide PNGs and PPTX.
 *
 * @param deckId - Deck identifier
 * @param idToken - Cognito ID token for API Gateway authorization
 * @returns Deck detail with slides array and pptxUrl
 */
export async function getDeck(deckId: string, idToken: string): Promise<DeckDetail> {
  if (IS_LOCAL) {
    const response = await fetch(`/api/decks/${deckId}`)
    if (!response.ok) throw new Error(`Failed to get deck: ${response.status}`)
    return response.json()
  }
  const base = await getApiBaseUrl()
  const response = await fetch(`${base}decks/${deckId}`, {
    headers: { Authorization: `Bearer ${idToken}` },
  })

  if (!response.ok) {
    throw new Error(`Failed to get deck: ${response.status}`)
  }

  return response.json()
}

/**
 * Fetch a presigned output.html URL for an HTML deck (cloud only; local opens the file instead).
 *
 * @param deckId - Deck identifier
 * @param purpose - "print" (inline, the print view) or "download" (attachment); both 15 minutes
 * @param idToken - Cognito ID token for API Gateway authorization
 * @returns The presigned URL and its lifetime in seconds
 * @throws Error when the deck is not readable or not built yet
 */
export async function fetchHtmlUrl(deckId: string, purpose: HtmlUrlPurpose, idToken: string): Promise<{ url: string; expiresIn: number }> {
  const base = await getApiBaseUrl()
  const response = await fetch(`${base}decks/${encodeURIComponent(deckId)}/html?purpose=${purpose}`, {
    headers: { Authorization: `Bearer ${idToken}` },
  })
  if (!response.ok) throw new Error(`Failed to get HTML URL: ${response.status}`)
  const data = (await response.json()) as { url?: string; expiresIn?: number }
  if (!data.url) throw new Error("No HTML URL returned")
  return { url: data.url, expiresIn: data.expiresIn ?? 0 }
}

/**
 * Update allowed fields on a deck (e.g. chatSessionId).
 *
 * @param deckId - Deck identifier
 * @param updates - Object with fields to update
 * @param idToken - Cognito ID token
 */
export async function patchDeck(deckId: string, updates: Record<string, string>, idToken: string): Promise<void> {
  // Local mode links the chat session in the invoke route (.session); there is no PATCH route.
  if (IS_LOCAL) return
  const base = await getApiBaseUrl()
  await fetch(`${base}decks/${deckId}`, {
    method: "PATCH",
    headers: { Authorization: `Bearer ${idToken}`, "Content-Type": "application/json" },
    body: JSON.stringify(updates),
  })
}

/**
 * Write `specs/outline.md` for a deck (storyboard editor "send changes").
 *
 * Unconditional overwrite — the caller follows up with a chat message carrying the diff,
 * so the agent reconciles its own context. Same URL shape in cloud (Lambda) and local
 * (API Route) modes.
 *
 * @param deckId - Deck identifier
 * @param content - Full outline.md text
 * @param idToken - Cognito ID token (ignored in local mode)
 * @throws Error with the server's message when the write is rejected
 */
export async function putOutline(deckId: string, content: string, idToken: string): Promise<void> {
  const base = await getApiBaseUrl()
  const response = await fetch(`${base}decks/${deckId}/specs/outline`, {
    method: "PUT",
    headers: { Authorization: `Bearer ${idToken}`, "Content-Type": "application/json" },
    body: JSON.stringify({ content }),
  })
  if (!response.ok) {
    let message = `HTTP ${response.status}`
    try {
      const data = (await response.json()) as { error?: string }
      if (data.error) message = data.error
    } catch {
      /* non-JSON error body */
    }
    throw new Error(message)
  }
}

/** The server's `error` message, else `HTTP <status>`. */
async function responseError(response: Response): Promise<string> {
  try {
    const data = (await response.json()) as { error?: string }
    if (data.error) return data.error
  } catch {
    /* non-JSON error body */
  }
  return `HTTP ${response.status}`
}

/**
 * Create a change request from the comment tool's frames: the server writes
 * `reviews/<id>.json` for the composers and returns the chat message to send as-is.
 * Same URL shape in cloud (Lambda) and local (API Route) modes.
 *
 * @param deckId - Deck identifier
 * @param submission - Note and comments (rects in slide px, integers)
 * @param idToken - Cognito ID token (ignored in local mode)
 * @returns The review id and the chat message
 * @throws Error with the server's message when the request is rejected
 */
export async function createReview(deckId: string, submission: ReviewSubmission, idToken: string): Promise<{ id: string; message: string }> {
  const base = await getApiBaseUrl()
  const response = await fetch(`${base}decks/${deckId}/reviews`, {
    method: "POST",
    headers: { Authorization: `Bearer ${idToken}`, "Content-Type": "application/json" },
    body: JSON.stringify(submission),
  })
  if (!response.ok) throw new Error(await responseError(response))
  const data = (await response.json()) as { id?: unknown; message?: unknown }
  if (typeof data.id !== "string" || typeof data.message !== "string") throw new Error("Invalid review response")
  return { id: data.id, message: data.message }
}

export interface SlideSearchResult {
  deckId: string
  slug: string
  deckName: string
  ownerAlias: string
  pageNumber: number
  score: number
  excerpt: string
  previewUrl: string | null
}

/**
 * Search slides via Bedrock Knowledge Base.
 *
 * @param query - Search query string
 * @param idToken - Cognito ID token
 * @returns Array of matching slides with preview URLs
 */
export async function searchSlides(query: string, idToken: string): Promise<SlideSearchResult[]> {
  if (IS_LOCAL) return []
  const base = await getApiBaseUrl()
  const resp = await fetch(`${base}slides/search?q=${encodeURIComponent(query)}`, {
    headers: { Authorization: `Bearer ${idToken}` },
  })
  if (!resp.ok) return []
  const data = await resp.json()
  return data.results || []
}

export interface ChatMessage {
  role: "user" | "assistant"
  content: string
  timestamp: number
}

export interface ChatHistoryResult {
  messages: ChatMessage[]
  /** True when the backend dropped oldest messages to fit the response size limit. */
  truncated: boolean
}

/**
 * Fetch chat history for a session.
 *
 * @param sessionId - Conversation session ID
 * @param idToken - Cognito ID token
 * @returns Messages sorted by timestamp, plus a truncation flag
 */
export async function getChatHistory(sessionId: string, idToken: string, deckId?: string): Promise<ChatHistoryResult> {
  if (IS_LOCAL) {
    if (!deckId || deckId === "new") return { messages: [], truncated: false }
    // Load session context + saved messages
    const res = await fetch("/api/agent/load", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ sessionId, deckId }),
    })
    if (!res.ok) return { messages: [], truncated: false }
    const data = await res.json()
    return { messages: data.messages || [], truncated: false }
  }
  const base = await getApiBaseUrl()
  const response = await fetch(`${base}chat/${sessionId}`, {
    headers: { Authorization: `Bearer ${idToken}` },
  })

  if (!response.ok) return { messages: [], truncated: false }

  const data = await response.json()
  return { messages: data.messages || [], truncated: data.truncated === true }
}

/**
 * Update deck visibility (public/private).
 *
 * @param deckId - Deck identifier
 * @param visibility - "public" or "private"
 * @param idToken - Cognito ID token
 */
export async function updateVisibility(deckId: string, visibility: "public" | "private", idToken: string): Promise<void> {
  const base = await getApiBaseUrl()
  await fetch(`${base}decks/${deckId}`, {
    method: "PATCH",
    headers: { Authorization: `Bearer ${idToken}`, "Content-Type": "application/json" },
    body: JSON.stringify({ visibility }),
  })
}

/**
 * List public decks.
 *
 * @param idToken - Cognito ID token
 * @returns Array of public deck summaries
 */
export async function listPublicDecks(idToken: string): Promise<DeckSummary[]> {
  if (IS_LOCAL) return []
  const base = await getApiBaseUrl()
  const response = await fetch(`${base}decks/public`, {
    headers: { Authorization: `Bearer ${idToken}` },
  })
  if (!response.ok) return []
  const data = await response.json()
  return data.decks
}

/**
 * Soft-delete a deck.
 *
 * @param deckId - Deck identifier
 * @param idToken - Cognito ID token
 */
export async function deleteDeck(deckId: string, idToken: string): Promise<void> {
  if (IS_LOCAL) {
    const resp = await fetch(`/api/decks/${deckId}`, { method: "DELETE" })
    if (!resp.ok) throw new Error(`Failed to delete deck: ${resp.status}`)
    return
  }
  const base = await getApiBaseUrl()
  const resp = await fetch(`${base}decks/${deckId}`, {
    method: "DELETE",
    headers: { Authorization: `Bearer ${idToken}` },
  })
  if (!resp.ok) throw new Error(`Failed to delete deck: ${resp.status}`)
}

/**
 * Toggle favorite status for a deck.
 *
 * @param deckId - Deck identifier
 * @param action - "add" or "remove"
 * @param idToken - Cognito ID token
 * @returns Whether the deck is now favorited
 */
export async function toggleFavorite(deckId: string, action: "add" | "remove", idToken: string): Promise<boolean> {
  const base = await getApiBaseUrl()
  const resp = await fetch(`${base}decks/${deckId}/favorite`, {
    method: "POST",
    headers: { Authorization: `Bearer ${idToken}`, "Content-Type": "application/json" },
    body: JSON.stringify({ action }),
  })
  if (!resp.ok) throw new Error(`Failed to toggle favorite: ${resp.status}`)
  const data = await resp.json()
  return data.favorited
}

/**
 * List user's favorite decks.
 *
 * @param idToken - Cognito ID token
 * @returns Array of favorite deck summaries
 */
export async function listFavorites(idToken: string): Promise<DeckSummary[]> {
  if (IS_LOCAL) return []
  const base = await getApiBaseUrl()
  const resp = await fetch(`${base}decks/favorites`, {
    headers: { Authorization: `Bearer ${idToken}` },
  })
  if (!resp.ok) return []
  const data = await resp.json()
  return data.decks
}


/**
 * Batch-fetch presigned URLs for specific slide PNGs.
 * Uses session-level cache to avoid redundant API calls.
 *
 * @param items - Array of {deckId, slug} to fetch
 * @param idToken - Cognito ID token
 * @returns Map of "deckId:slug" to presigned URL (or null)
 */
export async function batchGetSlidePreviewUrls(
  items: { deckId: string; slug: string }[],
  idToken: string,
): Promise<Map<string, string | null>> {
  const result = new Map<string, string | null>()
  const uncached: { deckId: string; slug: string }[] = []

  for (const item of items) {
    const key = `${item.deckId}:${item.slug}`
    if (previewUrlCache.has(key)) {
      result.set(key, previewUrlCache.get(key)!)
    } else {
      uncached.push(item)
    }
  }

  if (uncached.length === 0) return result

  const base = await getApiBaseUrl()
  const response = await fetch(`${base}slides/previews`, {
    method: "POST",
    headers: {
      Authorization: `Bearer ${idToken}`,
      "Content-Type": "application/json",
    },
    body: JSON.stringify(uncached),
  })

  if (response.ok) {
    const data: { deckId: string; slug: string; previewUrl: string | null }[] = await response.json()
    for (const item of data) {
      const key = `${item.deckId}:${item.slug}`
      previewUrlCache.set(key, item.previewUrl)
      result.set(key, item.previewUrl)
    }
  }

  return result
}

/** The layer a style or template comes from: the product (`builtin`), the organisation pack (`org`) or the user. */
export type LibraryKind = "builtin" | "org" | "user"

/** What a refused user style or template write answers; `code` is `name_reserved` when the organisation uses the name. */
export interface LibraryWriteError {
  error?: string
  code?: string
}

/** Style entry returned by GET /styles. */
export interface StyleEntry {
  name: string
  description: string
  html: string
  /** A built-in or organisation style the user hid: shown only on the Styles page, on request. */
  hidden: boolean
  kind: LibraryKind
  /** The organisation's default style (listed first). */
  default?: boolean
  /** The layers whose same-name item this one hides (a user style over an organisation one: `["org"]`). */
  shadows?: string[]
}

/**
 * Fetch available styles with cover slide HTML.
 *
 * @param idToken - Cognito ID token for API Gateway authorization
 * @returns Array of style entries
 * @throws Error when the answer is not OK (the list could not be read)
 */
export async function fetchStyles(idToken: string): Promise<StyleEntry[]> {
  const base = await getApiBaseUrl()
  const res = await fetch(`${base}styles`, {
    headers: { Authorization: `Bearer ${idToken}` },
  })
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  const data = await res.json()
  // Backfill defaults for APIs that don't yet return hidden/kind
  return (data.styles || []).map((s: Partial<StyleEntry>) => ({
    ...s,
    hidden: s.hidden ?? false,
    kind: s.kind ?? "builtin",
  })) as StyleEntry[]
}

/**
 * Fetch one style: its stored HTML (`fullHtml`) and its display HTML with the catalog icons drawn in (`html`).
 *
 * @param name - Style name
 * @param idToken - Cognito ID token for API Gateway authorization
 * @returns The style, or null when the API does not return it
 */
export async function fetchStyleDetail(name: string, idToken: string): Promise<{ fullHtml?: string; html?: string } | null> {
  const base = await getApiBaseUrl()
  const res = await fetch(`${base}styles/${encodeURIComponent(name)}`, {
    headers: { Authorization: `Bearer ${idToken}` },
  })
  if (!res.ok) return null
  return res.json()
}

/**
 * Fetch the stored HTML of a single style (Export / Copy): icons stay references.
 *
 * @param name - Style name
 * @param idToken - Cognito ID token for API Gateway authorization
 * @returns Full HTML string, or empty string on error
 */
export async function fetchStyleHtml(name: string, idToken: string): Promise<string> {
  const data = await fetchStyleDetail(name, idToken)
  return data?.fullHtml || ""
}

/**
 * Fetch the display HTML of a single style: the catalog icons it references, drawn in.
 *
 * @param name - Style name
 * @param idToken - Cognito ID token for API Gateway authorization
 * @returns Display HTML (the stored HTML from an API without `html`), or empty string on error
 */
export async function fetchStylePreviewHtml(name: string, idToken: string): Promise<string> {
  const data = await fetchStyleDetail(name, idToken)
  return data?.html || data?.fullHtml || ""
}


/**
 * Toggle pin state for a style.
 *
 * @param name - Style name
 * @param pinned - New pin state
 * @param idToken - Cognito ID token for API Gateway authorization
 */
/**
 * Hide or show a built-in style or template for the signed-in user.
 *
 * @returns The error the server gave (e.g. the last visible one), or null on success
 */
export async function setBuiltinHidden(
  kind: "styles" | "templates", name: string, hidden: boolean, idToken: string,
): Promise<string | null> {
  const base = await getApiBaseUrl()
  const res = await fetch(`${base}${kind}/hide`, {
    method: "POST",
    headers: { "Content-Type": "application/json", Authorization: `Bearer ${idToken}` },
    body: JSON.stringify({ name, hidden }),
  })
  if (res.ok) return null
  const data = await res.json().catch(() => ({}))
  return (data as { error?: string }).error || `HTTP ${res.status}`
}


/**
 * Save a user style (import).
 *
 * @param name - Style name (alphanumeric, hyphens, underscores)
 * @param html - Full HTML content
 * @param idToken - Cognito ID token for API Gateway authorization
 */
export async function saveUserStyle(name: string, html: string, idToken: string): Promise<{ saved?: string } & LibraryWriteError> {
  const base = await getApiBaseUrl()
  const res = await fetch(`${base}styles/user`, {
    method: "POST",
    headers: { "Content-Type": "application/json", Authorization: `Bearer ${idToken}` },
    body: JSON.stringify({ name, html }),
  })
  return res.json()
}

/**
 * Delete a user style.
 *
 * @param name - Style name
 * @param idToken - Cognito ID token for API Gateway authorization
 */
export async function deleteUserStyle(name: string, idToken: string): Promise<{ deleted?: string; error?: string }> {
  const base = await getApiBaseUrl()
  const res = await fetch(`${base}styles/user/${encodeURIComponent(name)}`, {
    method: "DELETE",
    headers: { Authorization: `Bearer ${idToken}` },
  })
  return res.json()
}

export async function renameUserStyle(name: string, newName: string, idToken: string): Promise<{ renamed?: { from: string; to: string } } & LibraryWriteError> {
  const base = await getApiBaseUrl()
  const res = await fetch(`${base}styles/user/${encodeURIComponent(name)}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json", Authorization: `Bearer ${idToken}` },
    body: JSON.stringify({ newName }),
  })
  return res.json()
}

// ── Guide Management ──
//
// Guides are the third resource type with a per-user store, after styles and templates.
// No pin functions: guides have no pins and no default.

/** One row of a guide listing. No `source`: the block it is in says whose guide it is. */
export type GuideListingEntry = { name: string; description: string; tags: string[] }

/** What `GET /guides` returns: two blocks, the user's first. */
export type GuideListing = {
  user_guides?: GuideListingEntry[]
  bundled_guides?: GuideListingEntry[]
  invalid?: { path: string; category: string }[]
  error?: string
}

/**
 * List every guide the signed-in user can see: their own first, then the bundled ones.
 *
 * @param idToken - Cognito ID token for API Gateway authorization
 * @param role - Role tag to filter by; omit for every guide
 */
export async function listGuides(idToken: string, role = ""): Promise<GuideListing> {
  const base = await getApiBaseUrl()
  const query = role ? `?role=${encodeURIComponent(role)}` : ""
  const res = await fetch(`${base}guides${query}`, { headers: { Authorization: `Bearer ${idToken}` } })
  return res.json()
}

/**
 * Create or replace one of the user's guides. The service validates the name, the
 * frontmatter and the size, so a 400 names which of them failed.
 *
 * @param name - Guide name, with no dots or separators
 * @param text - The whole guide, frontmatter included
 * @param idToken - Cognito ID token for API Gateway authorization
 */
export async function saveUserGuide(name: string, text: string, idToken: string): Promise<{ saved?: string; error?: string }> {
  const base = await getApiBaseUrl()
  const res = await fetch(`${base}guides/user`, {
    method: "POST",
    headers: { "Content-Type": "application/json", Authorization: `Bearer ${idToken}` },
    body: JSON.stringify({ name, text }),
  })
  return res.json()
}

/**
 * Delete one of the user's guides.
 *
 * @param name - Guide name
 * @param idToken - Cognito ID token for API Gateway authorization
 */
export async function deleteUserGuide(name: string, idToken: string): Promise<{ deleted?: string; error?: string }> {
  const base = await getApiBaseUrl()
  const res = await fetch(`${base}guides/user/${encodeURIComponent(name)}`, {
    method: "DELETE",
    headers: { Authorization: `Bearer ${idToken}` },
  })
  return res.json()
}

export async function renameUserGuide(name: string, newName: string, idToken: string): Promise<{ renamed?: { from: string; to: string }; error?: string }> {
  const base = await getApiBaseUrl()
  const res = await fetch(`${base}guides/user/${encodeURIComponent(name)}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json", Authorization: `Bearer ${idToken}` },
    body: JSON.stringify({ newName }),
  })
  return res.json()
}

// ── Prompt Presets ──
//
// Instructions saved on the Prompts page and inserted from the chat's / picker. The id is
// made by the server; the writes return the status so the page can tell a preset deleted
// elsewhere (404) or changed meanwhile (409) from other failures.

/** What the preset writes return: the body the API sent, plus its HTTP status. */
export type PromptPresetWriteResult = { prompt?: PromptPreset; deleted?: string; error?: string; status: number }

/**
 * List the signed-in user's prompt presets (unsorted; the caller sorts them).
 * Throws when the request fails, so a page can tell a failure from an empty list.
 *
 * @param idToken - Cognito ID token for API Gateway authorization
 */
export async function listPromptPresets(idToken: string): Promise<PromptPreset[]> {
  const base = await getApiBaseUrl()
  const res = await fetch(`${base}prompts`, { headers: { Authorization: `Bearer ${idToken}` } })
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  const data = await res.json() as { prompts?: PromptPreset[] }
  return data.prompts ?? []
}

async function writePromptPreset(path: string, method: string, idToken: string, input?: PromptPresetInput): Promise<PromptPresetWriteResult> {
  const base = await getApiBaseUrl()
  const res = await fetch(`${base}${path}`, {
    method,
    headers: input
      ? { "Content-Type": "application/json", Authorization: `Bearer ${idToken}` }
      : { Authorization: `Bearer ${idToken}` },
    ...(input ? { body: JSON.stringify(input) } : {}),
  })
  return { ...(await res.json().catch(() => ({}))), status: res.status }
}

/**
 * Create a prompt preset.
 *
 * @param input - Title, description and body; the service trims and validates them
 * @param idToken - Cognito ID token for API Gateway authorization
 */
export async function createPromptPreset(input: PromptPresetInput, idToken: string): Promise<PromptPresetWriteResult> {
  return writePromptPreset("prompts", "POST", idToken, input)
}

/**
 * Replace one of the user's prompt presets (404 when it no longer exists).
 *
 * @param id - Preset id
 * @param input - Title, description and body
 * @param idToken - Cognito ID token for API Gateway authorization
 */
export async function updatePromptPreset(id: string, input: PromptPresetInput, idToken: string): Promise<PromptPresetWriteResult> {
  return writePromptPreset(`prompts/${encodeURIComponent(id)}`, "PUT", idToken, input)
}

/**
 * Delete one of the user's prompt presets.
 *
 * @param id - Preset id
 * @param idToken - Cognito ID token for API Gateway authorization
 */
export async function deletePromptPreset(id: string, idToken: string): Promise<PromptPresetWriteResult> {
  return writePromptPreset(`prompts/${encodeURIComponent(id)}`, "DELETE", idToken)
}

// ── Template Management ──

/** Template entry returned by GET /templates. */
export interface TemplateEntry {
  name: string
  kind: LibraryKind
  /** The organisation's default template (listed first). */
  default?: boolean
  /** The layers whose same-name item this one hides (a user template over an organisation one: `["org"]`). */
  shadows?: string[]
  description: string
  theme_colors: Record<string, string>
  fonts: { fullwidth?: string | null; halfwidth?: string | null }
  layout_count: number
  /** A built-in or organisation template the user hid: shown only on the Templates page, on request. */
  hidden?: boolean
}

/** Fetch all templates with metadata; throws when the answer is not OK (the list could not be read). */
export async function fetchTemplates(idToken: string): Promise<TemplateEntry[]> {
  const base = await getApiBaseUrl()
  const res = await fetch(`${base}templates`, {
    headers: { Authorization: `Bearer ${idToken}` },
  })
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  const data = await res.json()
  return (data.templates || []) as TemplateEntry[]
}

/** Download a template .pptx file via direct navigation (no CORS dependency). */
export async function downloadTemplate(name: string, idToken: string): Promise<void> {
  const base = await getApiBaseUrl()
  const res = await fetch(`${base}templates/${encodeURIComponent(name)}`, {
    headers: { Authorization: `Bearer ${idToken}` },
  })
  if (!res.ok) {
    throw new Error(`Failed to get download URL: ${res.status}`)
  }
  const data = await res.json()
  if (data.error || !data.downloadUrl) {
    throw new Error(data.error || "No download URL returned")
  }
  // Direct navigation — Content-Disposition on the presigned URL triggers download.
  // No CORS needed.
  window.location.href = data.downloadUrl
}

/** Upload a user template. */
export async function uploadTemplate(file: File, description: string, idToken: string): Promise<{ uploaded?: string } & LibraryWriteError> {
  const base = await getApiBaseUrl()
  const name = file.name.replace(/\.pptx$/, "")

  // Local mode: no S3/presigned URL — POST the file directly as multipart form-data.
  if (IS_LOCAL) {
    const form = new FormData()
    form.append("file", file)
    form.append("description", description)
    const res = await fetch(`${base}templates/user`, { method: "POST", body: form })
    return res.json()
  }

  // Step 1: Get presigned URL
  const presignRes = await fetch(`${base}templates/user/upload-url`, {
    method: "POST",
    headers: { Authorization: `Bearer ${idToken}`, "Content-Type": "application/json" },
    body: JSON.stringify({ name }),
  })
  const presignData = await presignRes.json()
  if (!presignRes.ok || presignData.error) return { error: presignData.error || "Failed to get upload URL", code: presignData.code }

  // Step 2: Upload directly to S3
  const uploadRes = await fetch(presignData.presignedUrl, {
    method: "PUT",
    headers: { "Content-Type": "application/vnd.openxmlformats-officedocument.presentationml.presentation" },
    body: file,
  })
  if (!uploadRes.ok) return { error: "Failed to upload file to S3" }

  // Step 3: Register and analyze
  const res = await fetch(`${base}templates/user`, {
    method: "POST",
    headers: { Authorization: `Bearer ${idToken}`, "Content-Type": "application/json" },
    body: JSON.stringify({ name, description }),
  })
  return res.json()
}

/** Delete a user template. */
export async function deleteTemplate(name: string, idToken: string): Promise<{ deleted?: string; error?: string }> {
  const base = await getApiBaseUrl()
  const res = await fetch(`${base}templates/user/${encodeURIComponent(name)}`, {
    method: "DELETE",
    headers: { Authorization: `Bearer ${idToken}` },
  })
  return res.json()
}

/** Update a user template's description. */
export async function updateTemplateDescription(name: string, description: string, idToken: string): Promise<{ updated?: string; error?: string }> {
  const base = await getApiBaseUrl()
  const res = await fetch(`${base}templates/user/${encodeURIComponent(name)}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json", Authorization: `Bearer ${idToken}` },
    body: JSON.stringify({ description }),
  })
  return res.json()
}

/** Update the current user's note for a builtin template. */
export async function updateBuiltinTemplateNote(name: string, description: string, idToken: string): Promise<{ updated?: string; error?: string }> {
  const base = await getApiBaseUrl()
  const res = await fetch(`${base}templates/builtin/${encodeURIComponent(name)}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json", Authorization: `Bearer ${idToken}` },
    body: JSON.stringify({ description }),
  })
  return res.json()
}

/** Rename a user template. */
export async function renameTemplate(name: string, newName: string, idToken: string): Promise<{ renamed?: { from: string; to: string } } & LibraryWriteError> {
  const base = await getApiBaseUrl()
  const res = await fetch(`${base}templates/user/${encodeURIComponent(name)}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json", Authorization: `Bearer ${idToken}` },
    body: JSON.stringify({ newName }),
  })
  return res.json()
}
