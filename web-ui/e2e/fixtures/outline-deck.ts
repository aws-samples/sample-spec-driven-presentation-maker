// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * A deck with an outline and no slides yet, for the outline's e2e tests: deck.json, specs/outline.md
 * (written as given, byte for byte) and specs/brief.md, in the e2e deck sandbox (SDPM_DECK_ROOT).
 */
import fs from "fs"
import path from "path"

/** The directory of a test deck in the sandbox. */
export function outlineDeckDir(deckId: string): string {
  if (!/^[a-z0-9-]+$/.test(deckId)) throw new Error(`not a test deck id: ${deckId}`)
  return path.resolve(__dirname, "..", ".tmp", "decks", deckId) // nosemgrep: path-join-resolve-traversal — constant test deck ids, checked above, in the sandbox
}

/** Write a deck named `name` whose outline is `outline`. */
export function writeOutlineDeck(deckId: string, name: string, outline: string, { brief = "# Brief\n\nWhat the deck is for.\n" }: { brief?: string } = {}): string {
  const dir = outlineDeckDir(deckId)
  fs.rmSync(dir, { recursive: true, force: true })
  fs.mkdirSync(path.join(dir, "specs"), { recursive: true }) // nosemgrep: path-join-resolve-traversal — under the checked dir
  fs.writeFileSync(path.join(dir, "deck.json"), JSON.stringify({ name })) // nosemgrep: path-join-resolve-traversal — under the checked dir
  fs.writeFileSync(path.join(dir, "specs", "brief.md"), brief) // nosemgrep: path-join-resolve-traversal — under the checked dir
  fs.writeFileSync(path.join(dir, "specs", "outline.md"), outline) // nosemgrep: path-join-resolve-traversal — under the checked dir
  return dir
}

/** The outline of a test deck as it is on disk now. */
export function readOutline(deckId: string): string {
  return fs.readFileSync(path.join(outlineDeckDir(deckId), "specs", "outline.md"), "utf-8") // nosemgrep: path-join-resolve-traversal — under the checked dir
}
