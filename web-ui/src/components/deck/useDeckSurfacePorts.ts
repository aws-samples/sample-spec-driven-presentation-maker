// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * useDeckSurfacePorts — the Web UI's side of the deck surface's ports (`@/deck-surface`).
 *
 * The surface shows a function only when its port is passed, so what the deck page can do
 * for this deck and this reader is decided here, once: a port is left out when it cannot be
 * served. This hook is where the page's services and the browser meet the surface; the
 * surface itself imports neither.
 *
 * Ports so far (the comment tool; later changes add the rest):
 * - `submitComments`: the API writes the review file and answers with the chat message.
 *   Left out when the reader cannot write to the deck's chat (a deck that is not theirs, a
 *   deck that is not open yet) and below the phone breakpoint, where comments are not drawn.
 * - `storage`: localStorage, wrapped so it never throws.
 */

import { useMemo } from "react"
import type { DeckPorts } from "@/deck-surface"
import { surfaceStorage } from "@/lib/surfaceStorage"
import { createReview } from "@/services/deckService"

export interface DeckSurfacePortsInput {
  /** The open deck; null while there is none to send to. */
  deckId: string | null
  /** Whether this reader may talk to the deck's agent (owner of an open deck). */
  canChat: boolean
  /** Phone width: the comment tool is not offered. */
  isMobile: boolean
  idToken: string
}

export type DeckSurfacePorts = Pick<DeckPorts, "submitComments" | "storage">

export function useDeckSurfacePorts({ deckId, canChat, isMobile, idToken }: DeckSurfacePortsInput): DeckSurfacePorts {
  return useMemo<DeckSurfacePorts>(() => ({
    submitComments: deckId && canChat && !isMobile
      ? (submission) => createReview(deckId, submission, idToken)
      : undefined,
    storage: surfaceStorage,
  }), [deckId, canChat, isMobile, idToken])
}
