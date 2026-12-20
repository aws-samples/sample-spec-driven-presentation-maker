// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/** A deck for tests: no spec, no slide, unless the change gives them. */

import type { DeckSnapshot } from "@/deck-surface/ports"

/** `stamps`: each slide's slug and stamp (null: no preview yet), in order. */
export function deckSnapshot(change: Partial<DeckSnapshot> = {}, stamps: Record<string, string | null> = {}): DeckSnapshot {
  return {
    deckId: "d1", title: "Deck", location: null, owner: null, format: "pptx",
    slideSize: { width: 1920, height: 1080 }, slideShape: null, brief: null, outline: null, artDirection: null, template: null,
    slides: Object.entries(stamps).map(([slug, stamp]) => ({ slug, built: null, stamp })),
    check: null, previewEnvironment: null, scriptWarnings: [], htmlDeck: null, ...change,
  }
}
