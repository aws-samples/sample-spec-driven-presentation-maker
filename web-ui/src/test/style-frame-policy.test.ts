// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * The style frames' policy (deck-surface/ui/styleFrame.ts) is the `style-frame` entry of
 * sdpm/sdpm/engine/html/outer_page_csp.json, which the MCP Apps views use too, and it opens the
 * frame's document before anything of the style. That it holds in a browser, for every Web UI
 * surface that shows a style, is in e2e/style-frame-csp.spec.ts.
 */
import fs from "fs"
import path from "path"
import { describe, expect, it } from "vitest"
import { STYLE_FRAME_POLICY, styleFrameDoc } from "@/deck-surface"

const META = `<meta http-equiv="Content-Security-Policy" content="${STYLE_FRAME_POLICY}">`

describe("style frame policy", () => {
  it("is the style-frame entry of outer_page_csp.json", () => {
    const file = path.join(__dirname, "..", "..", "..", "sdpm", "sdpm", "engine", "html", "outer_page_csp.json")
    const { "style-frame": directives } = JSON.parse(fs.readFileSync(file, "utf-8")) as { "style-frame": Record<string, string[]> }
    const rendered = Object.entries(directives).map(([name, sources]) => [name, ...sources].join(" ")).join("; ")
    expect(STYLE_FRAME_POLICY).toBe(rendered)
    expect(STYLE_FRAME_POLICY).not.toContain('"')
  })

  it("goes after a leading doctype, keeping it as written", () => {
    expect(styleFrameDoc("<!DOCTYPE html><html>x")).toBe(`<!DOCTYPE html>${META}<html>x`)
    expect(styleFrameDoc("\n \t<!doctype html>\n<p>")).toBe(`\n \t<!doctype html>${META}\n<p>`)
    expect(styleFrameDoc('<!DOCTYPE HTML PUBLIC "-//W3C//DTD HTML 4.01//EN"><p>'))
      .toBe(`<!DOCTYPE HTML PUBLIC "-//W3C//DTD HTML 4.01//EN">${META}<p>`)
  })

  it("is put in once: a document that already opens with it is returned as it is", () => {
    for (const doc of ["<!DOCTYPE html><p>x", "<p>x", "\n<!doctype html>\n<p>"]) {
      const once = styleFrameDoc(doc)
      expect(styleFrameDoc(once)).toBe(once)
    }
    // The policy anywhere but first does not count.
    expect(styleFrameDoc(`<p>${META}`)).toBe(`${META}<p>${META}`)
  })

  it("goes first when the document opens with anything but a doctype", () => {
    for (const doc of [
      "<html><head></head></html>",
      "<!-- c --><!DOCTYPE html><p>",
      "\u00a0<!DOCTYPE html><p>",
      "\ufeff<!DOCTYPE html><p>",
      "x<!DOCTYPE html>",
      "<!DOCTYP html><p>",
      "",
    ]) expect(styleFrameDoc(doc)).toBe(META + doc)
  })
})
