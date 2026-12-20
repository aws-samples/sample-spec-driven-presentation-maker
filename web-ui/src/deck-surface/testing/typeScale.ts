// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * The deck surface's scale of type (design §6.7), for the tests that hold a source to it: the
 * surface's (src/deck-surface/typeScale.test.ts) and the deck viewer's outer part's
 * (views/deck-viewer/typeScale.test.ts), which is written in the same scale.
 *
 *   11 px `text-[11px]` (badges, counts) · 12 px `text-xs` (supporting) · 14 px `text-sm`
 *   (everything read) · 15 px `text-[15px]` (an outline's claim) · 16 px `text-base` ·
 *   20 px `text-xl` (a document's title)
 *
 * and three weights, `font-normal`, `font-medium`, `font-semibold`; families sans and mono.
 */

import { SURFACE_COLOURS } from "@/deck-surface/tokens"

export const SIZES = ["text-[11px]", "text-xs", "text-sm", "text-[15px]", "text-base", "text-xl"]
export const WEIGHTS = ["font-normal", "font-medium", "font-semibold"]
export const FAMILIES = ["font-sans", "font-mono"]
/** `text-` classes that set no size: a colour of the surface (with an opacity), alignment, wrapping, overflow. */
export const TEXT_OTHER = new RegExp(
  `^text-(?:(?:${[...SURFACE_COLOURS].sort((a, b) => b.length - a.length).join("|")})(?:/\\d+)?|left|center|right|start|end|justify|wrap|nowrap|balance|pretty|ellipsis|clip)$`,
)
/** A `text-…` or `font-…` class, with an opacity or arbitrary value. */
export const CLASS = /(?<![\w-])(text|font)-(\[[^\]\s]*\]|[\w.-]+)(?:\/[\w.[\]%-]+)?/g
/** A size, a weight or a font set in CSS. */
export const CSS_FONT = /(?<![\w-])(font-size|font-weight|font)\s*:/g
