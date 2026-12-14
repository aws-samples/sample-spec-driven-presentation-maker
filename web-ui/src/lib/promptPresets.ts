// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * Prompt presets: instructions a user saves on the Prompts page and inserts from the chat's
 * `/` picker.
 *
 * The same rules as `api/prompt_presets.py` (the cloud API applies those; the local API
 * routes and the page's form apply these). tests/test_prompt_preset_limits.py parses the
 * limits and the id pattern below, so keep them plain integer literals.
 */

import type { PickerItem } from "./slashToken"

export const PROMPT_TITLE_MAX = 100
export const PROMPT_DESCRIPTION_MAX = 300
export const PROMPT_BODY_MAX = 5000
export const PROMPT_COUNT_MAX = 50
export const PROMPT_ID_RE = /^[0-9a-f]{32}$/

export interface PromptPresetInput {
  title: string
  description: string
  body: string
}

export interface PromptPreset extends PromptPresetInput {
  id: string
}

export type PresetProblem =
  | "nul"
  | "title-required"
  | "title-too-long"
  | "description-too-long"
  | "body-required"
  | "body-too-long"

/** The English error bodies the APIs send for each problem (same text as Python). */
export const PRESET_PROBLEM_MESSAGES: Record<PresetProblem, string> = {
  "nul": "title, description and body must not contain NUL characters",
  "title-required": "title is required",
  "title-too-long": `title is longer than ${PROMPT_TITLE_MAX} characters`,
  "description-too-long": `description is longer than ${PROMPT_DESCRIPTION_MAX} characters`,
  "body-required": "body is required",
  "body-too-long": `body is longer than ${PROMPT_BODY_MAX} characters`,
}

/** Length in code points, as Python's `len` counts it (an emoji is one character). */
function chars(text: string): number {
  return [...text].length
}

/** The first reason `input` cannot be saved, or null. Title and description are measured trimmed. */
export function presetProblem(input: PromptPresetInput): PresetProblem | null {
  const { title, description, body } = input
  if ([title, description, body].some(value => value.includes("\0"))) return "nul"
  const trimmedTitle = title.trim()
  if (!trimmedTitle) return "title-required"
  if (chars(trimmedTitle) > PROMPT_TITLE_MAX) return "title-too-long"
  if (chars(description.trim()) > PROMPT_DESCRIPTION_MAX) return "description-too-long"
  if (!body.trim()) return "body-required"
  if (chars(body) > PROMPT_BODY_MAX) return "body-too-long"
  return null
}

/** What is stored: title and description trimmed, the body as written. */
export function normalizePreset(input: PromptPresetInput): PromptPresetInput {
  return { title: input.title.trim(), description: input.description.trim(), body: input.body }
}

/** Presets ordered by title for `locale`; a new array. */
export function sortPresets<T extends { title: string }>(list: T[], locale: string): T[] {
  const collator = new Intl.Collator(locale)
  return [...list].sort((a, b) => collator.compare(a.title, b.title))
}

/** The preset as a `/` picker candidate: its title as the name, its body as what it inserts. */
export function toPickerItem(p: PromptPreset): PickerItem {
  return { kind: "prompt", id: p.id, name: p.title, description: p.description, body: p.body, source: "user" }
}
