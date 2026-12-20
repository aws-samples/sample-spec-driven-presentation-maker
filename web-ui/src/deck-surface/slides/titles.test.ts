// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0

import { describe, expect, it } from "vitest"
import { slideTitles } from "./titles"

const OUTLINE = "# Deck\n\n## Opening\n- [cover] Domains can be restored by the owner\n  - body: x\n- [empty]   \n- [why] Why it matters\n"

describe("slideTitles", () => {
  it("is the claim of the slug in the saved outline", () => {
    expect(slideTitles(OUTLINE, ["cover", "why"]).get("why")).toEqual({ title: "Why it matters", isSlug: false })
    expect(slideTitles(OUTLINE, ["cover"]).get("cover")).toEqual({ title: "Domains can be restored by the owner", isSlug: false })
  })

  it("is the slug for a slug the outline does not name, an empty claim, and a deck without an outline", () => {
    expect(slideTitles(OUTLINE, ["extra"]).get("extra")).toEqual({ title: "extra", isSlug: true })
    expect(slideTitles(OUTLINE, ["empty"]).get("empty")).toEqual({ title: "empty", isSlug: true })
    expect(slideTitles(null, ["cover"]).get("cover")).toEqual({ title: "cover", isSlug: true })
  })

  it("has one entry per slug, in the slugs' order", () => {
    expect([...slideTitles(OUTLINE, ["why", "cover"]).keys()]).toEqual(["why", "cover"])
  })
})
