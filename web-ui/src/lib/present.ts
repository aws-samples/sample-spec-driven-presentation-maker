// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * The Present page's address: `/decks/present/#<deckId>`. The deck id is in the fragment, as
 * on the deck page, so the static export has one page for every deck, and the address holds
 * no presigned URL: the page fetches one after sign-in, as the deck page does.
 */

/** A deck id the API accepts (the deck routes' own pattern). */
const DECK_ID_RE = /^[A-Za-z0-9._-]{1,128}$/

export function presentPath(deckId: string): string {
  return `/decks/present/#${encodeURIComponent(deckId)}`
}

/** The deck id in a Present page fragment, or null when it is not one. */
export function presentDeckId(hash: string): string | null {
  let id: string
  try {
    id = decodeURIComponent(hash.replace(/^#/, ""))
  } catch {
    return null
  }
  return DECK_ID_RE.test(id) && !id.startsWith(".") ? id : null
}
