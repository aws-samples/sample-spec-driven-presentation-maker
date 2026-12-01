// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * Type contract for the guide listing (REQ-5.5).
 *
 * `listGuides` has no caller in the UI, so `tsc` on its own accepts the old declaration as
 * readily as the new one. These assignments make the shape discriminating: the two-block
 * payload has to type-check, and the shape it replaced has to be rejected.
 *
 * Named `.typecheck.ts`, not `.test.ts`: `tsconfig.json` includes every `.ts` file while
 * `vitest.config.ts` collects `src/**​/*.test.{ts,tsx}`, so a `.test.ts` holding only type
 * assertions would fail `npm test` with no test suite found.
 */
import type { listGuides } from "./deckService"

type Listing = Awaited<ReturnType<typeof listGuides>>

// The shipped shape: two blocks, each entry carrying name, description and tags.
const ok: Listing = {
  user_guides: [{ name: "house-rules", description: "Mine.", tags: ["composer"] }],
  bundled_guides: [{ name: "verify", description: "Checks.", tags: ["composer"] }],
  invalid: [{ path: "user-guides/u1/broken.md", category: "tag-value" }],
}

// The shape this replaced: one `guides` list whose entries carried `source` and `always`.
const oneBlock: Listing = {
  // @ts-expect-error — a single `guides` block is no longer part of the listing
  guides: [{ name: "verify", description: "Checks.", source: "builtin", tags: ["composer"], always: true }],
}

// An entry may not carry `source`: which block it is in says whose guide it is.
const withSource: Listing = {
  // @ts-expect-error — `source` is not a field of a listing entry
  bundled_guides: [{ name: "verify", description: "Checks.", tags: ["composer"], source: "builtin" }],
}

// And it may not carry `always`. This case is separate from the two above on purpose: inside a
// block that is otherwise valid, so re-adding `always` to GuideListingEntry fails here and
// nowhere else. Folded into the `guides` case it would have been masked by that key's own error.
const withAlways: Listing = {
  // @ts-expect-error — `always` is not a field of a listing entry
  bundled_guides: [{ name: "verify", description: "Checks.", tags: ["composer"], always: true }],
}

export type { Listing }
export const _assertions = [ok, oneBlock, withSource, withAlways]
