// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * The deck viewer's own source files, for the tests that read them as text: everything under
 * views/deck-viewer but tests and this folder.
 */

import fs from "fs"
import path from "path"

export const VIEW = path.resolve(process.cwd(), "views/deck-viewer")
export const REPO = path.resolve(process.cwd(), "..")

export interface Source { file: string; text: string }

/** The view's files with one of `extensions`, `file` relative to views/deck-viewer. */
export function viewSources(...extensions: string[]): Source[] {
  return fs.readdirSync(VIEW, { withFileTypes: true })
    .filter((entry) => entry.isFile() && !entry.name.startsWith(".") && extensions.some((ext) => entry.name.endsWith(ext)) && !/\.test\.[^.]+$/.test(entry.name))
    .map((entry) => ({ file: entry.name, text: fs.readFileSync(path.join(VIEW, entry.name), "utf-8") })) // nosemgrep: path-join-resolve-traversal — test reads the checkout's own view directory
}
