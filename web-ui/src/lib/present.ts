// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * The Present page's address: `/present/#<deckId>`. The deck id is in the fragment, as
 * on the deck page, so the static export has one page for every deck, and the address holds
 * no presigned URL: the page fetches one after sign-in, as the deck page does. It is not under
 * `/decks/`: on the AWS stack, CloudFront's cache behaviour for two levels under `decks/` sends
 * those paths to the deck bucket with signed URLs only, where a page answers 403
 * (infra/test/web-ui-stack.test.ts checks every page).
 */

/** A deck id the API accepts (the deck routes' own pattern). */
const DECK_ID_RE = /^[A-Za-z0-9._-]{1,128}$/

export function presentPath(deckId: string): string {
  return `/present/#${encodeURIComponent(deckId)}`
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
