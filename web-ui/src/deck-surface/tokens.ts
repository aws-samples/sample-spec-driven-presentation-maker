// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * The names the deck surface reads for its look. The surface writes a colour as a Tailwind
 * class of one of these names (`bg-popover`, `text-human-text`) or as `var(--name)` in
 * surface.css, and nothing else; whoever draws the surface defines every name (the Web UI in
 * globals.css from tokens.css, with theme-names.css handing the colours to Tailwind).
 * rules.test.ts holds both sides to this list.
 */

/** Colours: `--<name>`, and `--color-<name>` for Tailwind. */
export const SURFACE_COLOURS = [
  // grounds
  "background", "background-raised", "background-hover", "background-panel",
  // what sits on a ground
  "card", "card-foreground", "popover", "popover-foreground", "muted", "primary", "primary-foreground",
  // text, three strengths
  "foreground", "foreground-secondary", "foreground-muted",
  // lines
  "border", "border-hover", "ring",
  // what a tint or a hairline is a share of: near white in the dark scheme, near black in the light one
  "overlay",
  // the human's annotation colour: fill, what is written on the fill, text on the ground
  "human", "human-ink", "human-text",
  // who: the five agents
  "agent-layout", "agent-content", "agent-visual", "agent-data", "agent-decorator",
  // errors, and a caution's words and icon (the external-access mark)
  "danger", "danger-text", "warning-text",
  // where the reader is (the outline's selected row): the line, text in its colour, the row's ground
  "here", "here-text", "here-soft",
  // the outline's chapters, in turn
  "chapter-1", "chapter-2", "chapter-3", "chapter-4", "chapter-5", "chapter-6",
  // the ground under the surface's root: the page's, or the host's (transparent in a view whose host sends no colour)
  "deck-ground",
] as const

/** Font families: `--<name>`. */
export const SURFACE_FONTS = ["font-sans", "font-mono", "font-document"] as const

/** The corner radius, and what is cast under a part that floats over the surface: `--<name>`. */
export const SURFACE_SHAPES = ["radius", "shadow-float"] as const

export type SurfaceColour = (typeof SURFACE_COLOURS)[number]
