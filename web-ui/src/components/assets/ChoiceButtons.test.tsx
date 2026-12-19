// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
import { describe, expect, it, vi } from "vitest"
import { fireEvent, render, screen } from "@testing-library/react"

import { ChoiceButtons } from "./ChoiceButtons"

describe("ChoiceButtons", () => {
  it("marks pressed options and reports presses", () => {
    const onPress = vi.fn()
    render(
      <ChoiceButtons
        label="Kind"
        options={[{ value: "logo", label: "Logo" }, { value: "photo", label: "Photo" }]}
        isPressed={(v) => v === "logo"}
        onPress={onPress}
        tabbable={false}
      />,
    )
    expect(screen.getByRole("group", { name: "Kind" })).toBeTruthy()
    const logo = screen.getByRole("button", { name: "Logo" })
    expect(logo.getAttribute("aria-pressed")).toBe("true")
    expect(logo.className).toContain("bg-foreground")
    expect(logo.getAttribute("tabindex")).toBe("-1")
    fireEvent.click(screen.getByRole("button", { name: "Photo" }))
    expect(onPress).toHaveBeenCalledWith("photo")
  })
})
