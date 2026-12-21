// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
import { describe, expect, it, vi } from "vitest"
import { render } from "@testing-library/react"
import { AutosizeTextarea, MEASURE_NAME } from "./AutosizeTextarea"

describe("AutosizeTextarea", () => {
  it("names the textarea the library measures with, and still calls onHeightChange", () => {
    const onHeightChange = vi.fn()
    render(<AutosizeTextarea name="note" aria-label="Note" defaultValue="x" onHeightChange={onHeightChange} />)
    const measuring = document.body.querySelector(':scope > textarea[aria-hidden="true"]')
    expect(measuring).not.toBeNull()
    expect(measuring?.getAttribute("name")).toBe(MEASURE_NAME)
    expect(onHeightChange).toHaveBeenCalled()
  })
})
