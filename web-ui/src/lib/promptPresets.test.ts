// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/** The preset rules; tests/test_api_prompt_presets.py holds the same cases for api/prompt_presets.py. */
import { describe, expect, it } from "vitest"
import {
  normalizePreset, presetProblem, PRESET_PROBLEM_MESSAGES, PROMPT_BODY_MAX, PROMPT_DESCRIPTION_MAX,
  PROMPT_TITLE_MAX, sortPresets, toPickerItem,
} from "./promptPresets"

const input = (fields: Partial<{ title: string; description: string; body: string }> = {}) => ({
  title: "Board update", description: "", body: "Five slides.", ...fields,
})

describe("presetProblem", () => {
  it("accepts a valid preset, an empty description included", () => {
    expect(presetProblem(input())).toBeNull()
  })

  it("refuses NUL in any field, before anything else", () => {
    expect(presetProblem(input({ title: "a\0" }))).toBe("nul")
    expect(presetProblem(input({ description: "\0" }))).toBe("nul")
    expect(presetProblem(input({ title: "", body: "\0" }))).toBe("nul")
  })

  it("requires a title that is not blank", () => {
    expect(presetProblem(input({ title: "" }))).toBe("title-required")
    expect(presetProblem(input({ title: " \t" }))).toBe("title-required")
  })

  it("requires a body that is not blank", () => {
    expect(presetProblem(input({ body: " \n " }))).toBe("body-required")
  })

  it.each([
    ["title", PROMPT_TITLE_MAX, "title-too-long"],
    ["description", PROMPT_DESCRIPTION_MAX, "description-too-long"],
    ["body", PROMPT_BODY_MAX, "body-too-long"],
  ] as const)("caps the %s at %i characters, an emoji or a kanji counting as one", (field, max, problem) => {
    expect(presetProblem(input({ [field]: "😀".repeat(max) }))).toBeNull()
    expect(presetProblem(input({ [field]: "日".repeat(max) }))).toBeNull()
    expect(presetProblem(input({ [field]: "日".repeat(max - 1) + "😀😀" }))).toBe(problem)
  })

  it("measures title and description trimmed", () => {
    expect(presetProblem(input({ title: ` ${"a".repeat(PROMPT_TITLE_MAX)} ` }))).toBeNull()
    expect(presetProblem(input({ description: ` ${"a".repeat(PROMPT_DESCRIPTION_MAX)} ` }))).toBeNull()
  })

  it("has an English message for every problem", () => {
    expect(PRESET_PROBLEM_MESSAGES["title-too-long"]).toBe("title is longer than 100 characters")
    expect(Object.keys(PRESET_PROBLEM_MESSAGES)).toHaveLength(6)
  })
})

describe("normalizePreset", () => {
  it("trims title and description and keeps the body as written", () => {
    expect(normalizePreset({ title: " T ", description: "\td\n", body: " b \n" }))
      .toEqual({ title: "T", description: "d", body: " b \n" })
  })
})

describe("sortPresets", () => {
  it("orders by title for the locale without changing the input", () => {
    const list = [{ title: "beta" }, { title: "Alpha" }, { title: "gamma" }]
    expect(sortPresets(list, "en").map(p => p.title)).toEqual(["Alpha", "beta", "gamma"])
    expect(list.map(p => p.title)).toEqual(["beta", "Alpha", "gamma"])
  })

  it("orders Japanese titles for ja", () => {
    const list = [{ title: "週次報告" }, { title: "あいさつ" }, { title: "Board" }]
    expect(sortPresets(list, "ja").map(p => p.title)).toEqual(["Board", "あいさつ", "週次報告"])
  })
})

describe("toPickerItem", () => {
  it("offers the preset as a user prompt candidate named by its title", () => {
    expect(toPickerItem({ id: "a".repeat(32), title: "Weekly", description: "d", body: "Five slides." })).toEqual({
      kind: "prompt", id: "a".repeat(32), name: "Weekly", description: "d", body: "Five slides.", source: "user",
    })
  })
})
