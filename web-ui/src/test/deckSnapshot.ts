// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * A deck as the surface reads it, for tests of the parts that draw one: every slug with a
 * stamp (or null for no preview), the rest of the snapshot given or left empty.
 */

import type { DeckSnapshot } from "@/deck-surface"

export function deckSnapshot(stamps: Record<string, string | null>, change: Partial<DeckSnapshot> = {}): DeckSnapshot {
  return {
    deckId: "d1", title: "Deck", location: null, owner: null, format: "pptx",
    slideSize: { width: 1920, height: 1080 }, slideShape: null,
    brief: null, outline: null, artDirection: null, template: null,
    slides: Object.entries(stamps).map(([slug, stamp]) => ({ slug, built: null, stamp })),
    check: null, previewEnvironment: null, scriptWarnings: [], htmlDeck: null,
    ...change,
  }
}
