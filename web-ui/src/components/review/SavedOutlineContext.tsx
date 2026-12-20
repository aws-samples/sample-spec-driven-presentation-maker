// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * SavedOutlineContext — the open deck's saved outline (`specs/outline.md` as last read, not the
 * edits not sent yet), for the chat's 修正依頼 card, which names each comment's slide the way
 * the Slides tab does (`slideTitles`: the slug's claim, else the slug).
 *
 * The chat sits outside the deck surface, so the page that holds both provides it around the
 * chat. Without a provider the card keeps its own labels.
 */

"use client"

import { createContext, useContext } from "react"

export interface SavedOutline {
  deckId: string
  /** The saved outline's text; null when the deck has none. */
  outline: string | null
}

const SavedOutlineContext = createContext<SavedOutline | null>(null)

export const SavedOutlineProvider = SavedOutlineContext.Provider

export function useSavedOutline(): SavedOutline | null {
  return useContext(SavedOutlineContext)
}
