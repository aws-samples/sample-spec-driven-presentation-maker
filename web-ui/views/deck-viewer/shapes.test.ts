// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0

import { describe, expect, it } from "vitest"
import {
  isArtDirection, isBlocks, isDeckPayload, isOutlineSaved, isReview, isSlidePreview, isStylePreviews, isStyles, isTemplates,
} from "./shapes"
import { deckPayload, imagePreview, styleParts, svgPreview } from "./testing/fixtures"

const without = (o: object, key: string) => Object.fromEntries(Object.entries(o).filter(([k]) => k !== key))

describe("the deck answer", () => {
  it("is the shape deck.py writes, with every nullable field null or set", () => {
    expect(isDeckPayload(deckPayload())).toBe(true)
    expect(isDeckPayload(deckPayload({
      name: null, slide_shape: [1920, 1440], brief: null, outline_text: null, art_direction: null, template: null,
      check: null, open: null, preview_environment: { status: "unavailable", missing: ["LibreOffice"], install: "brew install libreoffice" },
    }))).toBe(true)
  })

  it.each([
    "deck_id", "name", "writable", "format", "slide_size", "slide_shape", "brief", "outline_text", "art_direction", "template",
    "slides", "check", "preview_environment", "open",
  ])("is refused without %s", (key) => {
    expect(isDeckPayload(without(deckPayload(), key))).toBe(false)
  })

  it.each([
    ["a format of another kind", { format: "docx" }],
    ["a slide size of one number", { slide_size: [1920] }],
    ["a slide whose built is a string", { slides: [{ slug: "a", built: "yes", preview: null }] }],
    ["a slide without a preview field", { slides: [{ slug: "a", built: true }] }],
    ["a check whose errors are not strings", { check: { ok: false, errors: [1], warnings: [], slugs: [] } }],
    ["open without folder", { open: { file: true } }],
    ["a preview environment of another status", { preview_environment: { status: "ok", missing: [], install: "" } }],
    ["writable as a string", { writable: "true" }],
  ])("is refused with %s", (_what, change) => {
    expect(isDeckPayload({ ...deckPayload(), ...change })).toBe(false)
  })

  it("is refused when it is not an object", () => {
    expect([null, [], "deck", 3].map(isDeckPayload)).toEqual([false, false, false, false])
  })
})

describe("a slide's preview", () => {
  it("is SVG parts, a JPEG, or nothing", () => {
    expect(isSlidePreview(svgPreview)).toBe(true)
    expect(isSlidePreview(without(svgPreview, "detail"))).toBe(true)
    expect(isSlidePreview(without(svgPreview, "blocks"))).toBe(true)
    expect(isSlidePreview(imagePreview)).toBe(true)
    expect(isSlidePreview({ slug: "title", available: false })).toBe(true)
  })

  it.each([
    ["detail of another length than the components", { ...svgPreview, detail: svgPreview.detail.slice(0, 1) }],
    ["a component that is not a string", { ...svgPreview, components: ["<g/>", 3] }],
    ["a bbox without h", { ...svgPreview, detail: [{ ...svgPreview.detail[0], bbox: { x: 0, y: 0, w: 1 } }, svgPreview.detail[1]] }],
    ["a block without its height", { ...svgPreview, blocks: [{ x: 0, y: 0, width: 1 }] }],
    ["no stamp", without(svgPreview, "stamp")],
    ["a kind of its own", { ...svgPreview, kind: "pdf" }],
    ["an image without its data", without(imagePreview, "data")],
  ])("is refused with %s", (_what, answer) => {
    expect(isSlidePreview(answer)).toBe(false)
  })
})

describe("the other answers", () => {
  it("a slide's blocks", () => {
    expect(isBlocks({ slug: "a", stamp: "s", blocks: [{ x: 0, y: 0, width: 1, height: 1, html: "<p>", check: 1 }] })).toBe(true)
    expect(isBlocks({ slug: "a", stamp: null, blocks: [] })).toBe(true)
    expect(isBlocks({ slug: "a", stamp: "s", blocks: [{ x: 0, y: 0, width: 1, height: 1, html: "<p>" }] })).toBe(false)
    const block = (box: Record<string, number>) => ({ slug: "a", stamp: "s", blocks: [{ x: 0, y: 0, width: 1, height: 1, ...box, html: "<p>", check: 1 }] })
    expect(isBlocks(block({ x: 1.5 }))).toBe(false)
    expect(isBlocks(block({ width: -0.1 }))).toBe(false)
    expect(isBlocks(block({ y: Number.NaN }))).toBe(false)
    expect(isBlocks(block({ x: 0, y: 1, width: 0, height: 1 }))).toBe(true)
  })

  it("the art direction", () => {
    expect(isArtDirection({ available: true, stamp: "s", ...styleParts })).toBe(true)
    expect(isArtDirection({ available: true, stamp: "s", head: "", prelude: "", slides: ["<html>"], whole: true })).toBe(true)
    expect(isArtDirection({ available: false, stamp: null })).toBe(true)
    expect(isArtDirection({ available: true, stamp: "s", head: "", prelude: "", slides: [] })).toBe(false)
    expect(isArtDirection({ available: true, stamp: null, ...styleParts })).toBe(false)
  })

  it("styles, templates and style previews", () => {
    const choice = { name: "ink", description: "Dark", source: "builtin" }
    expect(isStyles({ styles: [choice, { ...choice, source: "user" }] })).toBe(true)
    expect(isStyles({ styles: [{ ...choice, source: "shared" }] })).toBe(false)
    expect(isTemplates({ templates: [choice] })).toBe(true)
    expect(isTemplates({ styles: [choice] })).toBe(false)
    expect(isStylePreviews({ previews: { ink: styleParts }, missing: ["gone"] })).toBe(true)
    expect(isStylePreviews({ previews: { ink: { head: "" } }, missing: [] })).toBe(false)
  })

  it("a saved review and a saved outline", () => {
    expect(isReview({ id: "20260101-000000-0001", message: "[review:…]" })).toBe(true)
    expect(isReview({ id: 1, message: "" })).toBe(false)
    expect(isOutlineSaved({ bytes: 10, replaced: false })).toBe(true)
    expect(isOutlineSaved({ bytes: 10 })).toBe(false)
  })
})
