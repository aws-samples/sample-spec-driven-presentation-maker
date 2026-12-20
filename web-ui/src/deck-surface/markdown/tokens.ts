// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * The deck surface reads Markdown (the brief, an art direction of the older form) with
 * marked's lexer, GitHub's dialect, and draws the tokens itself (Markdown.tsx): marked's own
 * HTML is never made, so nothing a document says can become markup of the surface.
 *
 * This is the one file of the surface that imports marked (eslint.config.mjs).
 */

import { Lexer, type Token, type Tokens } from "marked"

export type { Token, Tokens }

/** The blocks of a Markdown document, in order. */
export function lexMarkdown(text: string): Token[] {
  return Lexer.lex(text, { gfm: true })
}
