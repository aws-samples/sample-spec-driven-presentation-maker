// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * The document of one slide of a style, for a `ScaledFrame`: the style's head, its icon sprites
 * (`prelude`, so `<use href="#…">` resolves) and the slide, with the page's margins and zoom
 * reset so the slide fills the 1920 × 1080 frame. A style without slide marks is one whole
 * document (`slides[0]`), drawn as it is with the same reset.
 */

import type { StyleParts } from "@/deck-surface/ports"

const RESET = "<style data-preview-reset>html,body{margin:0!important;padding:0!important;zoom:1!important;overflow:hidden!important}"
  + ".slide{margin:0 auto!important}</style>"

const WHOLE = /^\s*(?:<!doctype|<html[\s>])/i

export function slideDocument(parts: StyleParts, index: number): string {
  const slide = parts.slides[index] ?? ""
  if (!parts.head && !parts.prelude && WHOLE.test(slide)) {
    return slide.includes("</head>") ? slide.replace("</head>", `${RESET}</head>`) : RESET + slide
  }
  return `<!DOCTYPE html><html><head>${parts.head}${RESET}</head><body>${parts.prelude}${slide}</body></html>`
}
