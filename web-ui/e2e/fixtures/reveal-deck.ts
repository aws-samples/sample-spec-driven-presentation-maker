// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * A real reveal.js deck for the e2e tests: the vendored reveal.js and notes plugin, and the
 * engine's own `Reveal.initialize` script (reveal-config.js, kept equal to the engine's by
 * tests/test_web_ui_e2e_reveal_fixture.py), since the e2e job has no Python to build one.
 */
import fs from "fs"
import path from "path"

const VENDOR = path.resolve(__dirname, "..", "..", "..", "sdpm", "vendor", "revealjs")
const VENDOR_FILES = {
  "reveal.css": path.join(VENDOR, "reveal.css"),
  "reveal.js": path.join(VENDOR, "reveal.js"),
  "plugin/notes.js": path.join(VENDOR, "plugin", "notes.js"),
}

/** Text for a `<script>` / `<style>`: nothing in it may close the element early. */
function inline(text: string, tag: "script" | "style"): string {
  return tag === "script" ? text.replace(/<\/script/gi, "<\\/script") : text.replace(/<\/style/gi, "<\\/style")
}

/** One slide: its title, and its notes as HTML ("" for none). */
export interface TestSlide {
  title: string
  notes: string
}

export function revealDeckHtml(slides: TestSlide[]): string {
  const vendor = (name: keyof typeof VENDOR_FILES) => fs.readFileSync(VENDOR_FILES[name], "utf-8")
  const config = fs.readFileSync(path.join(__dirname, "reveal-config.js"), "utf-8")
  const section = ({ title, notes }: TestSlide) =>
    `<section><h1>${title}</h1>${notes ? `<aside class="notes">${notes}</aside>` : ""}</section>`
  return [
    "<!doctype html><html><head><meta charset=\"utf-8\"><title>deck</title>",
    `<style>${inline(vendor("reveal.css"), "style")}</style></head><body>`,
    "<div class=\"reveal\"><div class=\"slides\">",
    ...slides.map(section),
    "</div></div>",
    `<script>${inline(vendor("reveal.js"), "script")}</script>`,
    `<script>${inline(vendor("plugin/notes.js"), "script")}</script>`,
    `<script>${inline(config, "script")}</script>`,
    "</body></html>",
  ].join("\n")
}

/** Write an HTML deck named `name` into the e2e deck sandbox (SDPM_DECK_ROOT). */
export function writeHtmlDeck(deckId: string, name: string, html: string): void {
  if (!/^[a-z0-9-]+$/.test(deckId)) throw new Error(`not a test deck id: ${deckId}`)
  const dir = path.resolve(__dirname, "..", ".tmp", "decks", deckId) // nosemgrep: path-join-resolve-traversal — constant test deck ids, checked above, in the sandbox
  fs.mkdirSync(path.join(dir, "specs"), { recursive: true }) // nosemgrep: path-join-resolve-traversal — under the checked dir
  fs.writeFileSync(path.join(dir, "deck.json"), JSON.stringify({ name, outputFormat: "html" })) // nosemgrep: path-join-resolve-traversal — under the checked dir
  fs.writeFileSync(path.join(dir, "output.html"), html) // nosemgrep: unknown-value-with-script-tag, path-join-resolve-traversal — a test deck built from the repository's own vendored files, written into the e2e sandbox
}
