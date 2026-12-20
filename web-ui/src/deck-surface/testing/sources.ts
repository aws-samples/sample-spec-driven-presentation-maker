// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * The surface's own source files, for the tests that read them as text (the type scale, the
 * colour names, the words): everything under src/deck-surface but tests and this folder.
 */

import fs from "fs"
import path from "path"

export const SRC = path.resolve(process.cwd(), "src")
export const SURFACE = path.join(SRC, "deck-surface")

export interface Source { file: string; text: string }

function under(dir: string): string[] {
  return fs.readdirSync(dir, { withFileTypes: true }).flatMap((entry) => {
    const full = path.join(dir, entry.name) // nosemgrep: path-join-resolve-traversal — test walks the checkout's own src directory
    if (entry.isDirectory()) return entry.name === "testing" ? [] : under(full)
    return [full]
  })
}

/** The surface's files with one of `extensions` (".tsx", ".css"), `file` relative to the surface. */
export function surfaceSources(...extensions: string[]): Source[] {
  return under(SURFACE)
    .filter((full) => extensions.some((ext) => full.endsWith(ext)) && !/\.test\.[^/]+$/.test(full))
    .map((full) => ({ file: path.relative(SURFACE, full).split(path.sep).join("/"), text: fs.readFileSync(full, "utf-8") }))
}

/** `text` without its comments (block and line), line breaks kept. */
export function withoutComments(text: string): string {
  return text
    .replace(/\/\*[\s\S]*?\*\//g, (comment) => comment.replace(/[^\n]/g, " "))
    .replace(/(^|[^:"'`\\])\/\/[^\n]*/g, (line, before: string) => before + " ".repeat(line.length - before.length))
}

export const lineAt = (text: string, index: number) => text.slice(0, index).split("\n").length
