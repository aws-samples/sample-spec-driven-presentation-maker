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
 * - `tellChat`: sends the message through the chat panel and resolves once it is in the chat
 *   (the agent's turn is not waited for); throws when the chat refused it. Left out when the
 *   reader cannot chat.
 * - `saveOutline`: writes `specs/outline.md` through the API (the server keeps no base to
 *   compare with, so it never reports `replaced`). Left out when the reader cannot chat with
 *   the open deck: the outline is then read-only.
 * - `storage`: localStorage, wrapped so it never throws.
 */

import { useMemo, type RefObject } from "react"
import { useTranslations } from "next-intl"
import type { DeckPorts } from "@/deck-surface"
import type { ChatPanelHandle } from "@/components/chat/ChatPanel"
import { surfaceStorage } from "@/lib/surfaceStorage"
import { createReview, putOutline } from "@/services/deckService"

export interface DeckSurfacePortsInput {
  /** The open deck; null while there is none to send to. */
  deckId: string | null
  /** Whether this reader may talk to the deck's agent (owner of an open deck). */
  canChat: boolean
  /** Phone width: the comment tool is not offered. */
  isMobile: boolean
  idToken: string
  /** The deck page's chat panel, which `tellChat` sends through. */
  chatRef: RefObject<ChatPanelHandle | null>
}

export type DeckSurfacePorts = Pick<DeckPorts, "submitComments" | "storage" | "tellChat" | "saveOutline">

export function useDeckSurfacePorts({ deckId, canChat, isMobile, idToken, chatRef }: DeckSurfacePortsInput): DeckSurfacePorts {
  const t = useTranslations("decksPage")
  return useMemo<DeckSurfacePorts>(() => ({
    submitComments: deckId && canChat && !isMobile
      ? (submission) => createReview(deckId, submission, idToken)
      : undefined,
    tellChat: canChat
      ? async ({ text, display }, options) => {
        const chat = chatRef.current
        const ok = chat ? await chat.sendMessage(text, { displayContent: display, onTurnFailed: options?.onTurnFailed }) : false
        if (!ok) throw new Error(t("chatRefused"))
        return "sent"
      }
      : undefined,
    saveOutline: deckId && canChat
      ? (text) => putOutline(deckId, text, idToken).then(() => ({ replaced: false }))
      : undefined,
    storage: surfaceStorage,
  }), [deckId, canChat, isMobile, idToken, chatRef, t])
}
