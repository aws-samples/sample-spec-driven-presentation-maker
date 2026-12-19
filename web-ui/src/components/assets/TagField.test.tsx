// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * Tag field: the most used tags on an empty field, a kind word sets the kind instead of a tag,
 * a normalised prefix finds the stored spelling, Esc on an empty field goes on, and nothing
 * happens on the Enter that confirms IME input.
 */
import { describe, expect, it, vi } from "vitest"
import { fireEvent, screen } from "@testing-library/react"

import { renderWithIntl } from "@/test/renderWithIntl"
import { mergeTagCounts, type WordValue } from "@/lib/assets/tagMatch"
import { TagField } from "./TagField"

const kindWords: WordValue[] = [{ value: "logo", words: ["logo", "ロゴ"] }, { value: "photo", words: ["photo", "写真"] }]
const bgWords: WordValue[] = [{ value: "dark", words: ["dark", "暗い背景"] }, { value: "light", words: ["light", "明るい背景"] }]
const pool = mergeTagCounts([
  { tag: "ブランド", count: 4, lastUsed: "" },
  { tag: "office", count: 2, lastUsed: "" },
  { tag: "logo", count: 9, lastUsed: "" },
], new Map())

function setup(extra: Partial<Parameters<typeof TagField>[0]> = {}) {
  const props = {
    id: "tags",
    chips: [],
    onAdd: vi.fn(),
    onRemove: vi.fn(),
    onFixed: vi.fn(),
    onEscape: vi.fn(),
    pool,
    kindWords,
    bgWords,
    pressed: () => false,
    maxTags: 20,
    maxTagLength: 40,
    placement: "inline" as const,
    ...extra,
  }
  renderWithIntl(<TagField {...props} />, { locale: "ja" })
  const input = screen.getByPlaceholderText("タグを入力して Enter")
  return { props, input }
}

describe("TagField", () => {
  it("shows the most used tags when it gets the focus, never kind words", () => {
    const { input } = setup()
    fireEvent.focus(input)
    const options = screen.getAllByRole("option").map((o) => o.textContent)
    expect(options).toEqual(["ブランド4", "office2"])
  })

  it("offers the kind for a kind word and sets it on Enter", () => {
    const { input, props } = setup()
    fireEvent.focus(input)
    fireEvent.change(input, { target: { value: "Logo" } })
    expect(screen.getAllByRole("option").map((o) => o.textContent)).toEqual(["種類をロゴにする"])
    fireEvent.keyDown(input, { key: "Enter" })
    expect(props.onFixed).toHaveBeenCalledWith("kind", "logo")
    expect(props.onAdd).not.toHaveBeenCalled()
  })

  it("adds the stored spelling for a normalised prefix", () => {
    const { input, props } = setup()
    fireEvent.focus(input)
    fireEvent.change(input, { target: { value: "ぶら" } })
    fireEvent.keyDown(input, { key: "Enter" })
    expect(props.onAdd).toHaveBeenCalledWith("ブランド")
  })

  it("adds a new tag through the add line", () => {
    const { input, props } = setup()
    fireEvent.focus(input)
    fireEvent.change(input, { target: { value: "新オフィス" } })
    expect(screen.getByRole("option").textContent).toBe("「新オフィス」をタグとして追加")
    fireEvent.keyDown(input, { key: "Enter" })
    expect(props.onAdd).toHaveBeenCalledWith("新オフィス")
  })

  it("Esc closes the suggestions first, and on an empty field goes on", () => {
    const { input, props } = setup()
    fireEvent.focus(input)
    fireEvent.change(input, { target: { value: "off" } })
    fireEvent.keyDown(input, { key: "Escape" })
    expect(screen.queryAllByRole("option")).toHaveLength(0)
    expect(props.onEscape).not.toHaveBeenCalled()
    fireEvent.change(input, { target: { value: "" } })
    fireEvent.keyDown(input, { key: "Escape" })
    expect(props.onEscape).toHaveBeenCalled()
  })

  it("does nothing on Enter while an IME is composing", () => {
    const { input, props } = setup()
    fireEvent.focus(input)
    fireEvent.change(input, { target: { value: "ぶら" } })
    fireEvent.keyDown(input, { key: "Enter", isComposing: true })
    fireEvent.keyDown(input, { key: "Enter", keyCode: 229 })
    expect(props.onAdd).not.toHaveBeenCalled()
  })

  it("moves with the arrow keys and removes the last own tag on Backspace", () => {
    const onRemoveLast = vi.fn()
    const { input } = setup({ onRemoveLast, chips: [{ tag: "kit", auto: true }, { tag: "a", auto: false }] })
    fireEvent.focus(input)
    fireEvent.keyDown(input, { key: "ArrowDown" })
    expect(input.getAttribute("aria-activedescendant")).toBe("tags-opt-0")
    fireEvent.keyDown(input, { key: "ArrowRight" })
    expect(input.getAttribute("aria-activedescendant")).toBe("tags-opt-1")
    fireEvent.keyDown(input, { key: "Backspace" })
    expect(onRemoveLast).toHaveBeenCalled()
    expect(screen.getByText("kit").getAttribute("title")).toBe("フォルダ名から")
  })
})
