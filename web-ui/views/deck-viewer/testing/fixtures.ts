// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * Answers of `app_action` as sdpm/sdpm/tools/apps/deck.py writes them, for the view's tests.
 */

import type { DeckPayload } from "../shapes"

export function deckPayload(change: Partial<DeckPayload> = {}): DeckPayload {
  return {
    deck_id: "decks/q3",
    name: "Q3 review",
    writable: true,
    format: "pptx",
    slide_size: [1920, 1080],
    slide_shape: null,
    brief: "# Brief\n",
    outline_text: "# Q3\n- [title] Q3\n- [plan] The plan\n",
    art_direction: "4c2a",
    template: "sample",
    slides: [
      { slug: "title", built: true, preview: "a1" },
      { slug: "plan", built: false, preview: null },
    ],
    check: { ok: true, errors: [], warnings: [], slugs: ["title", "plan"] },
    preview_environment: null,
    open: { file: true, folder: true },
    ...change,
  }
}

export const svgPreview = {
  slug: "title", available: true, kind: "svg", stamp: "a1",
  viewBox: "0 0 1920 1080", bgFill: "#fff", bgSvg: null, components: ["<g id=\"t\"/>", "<rect/>"], defs: "",
  detail: [
    { class: "content", bbox: { x: 0, y: 0, w: 10, h: 10 }, changed: true, chars: 4 },
    { class: "layout", bbox: null, changed: false, chars: 0 },
  ],
  blocks: [{ x: 0.1, y: 0.1, width: 0.5, height: 0.5 }],
}

export const imagePreview = { slug: "title", available: true, kind: "image", mimeType: "image/jpeg", data: "AAAA", stamp: "j1" }

export const styleParts = { head: "<style></style>", prelude: "", slides: ["<section>1</section>", "<section>2</section>"] }
