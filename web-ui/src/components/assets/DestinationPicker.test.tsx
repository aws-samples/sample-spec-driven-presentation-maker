// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
import { describe, expect, it, vi } from "vitest"
import { fireEvent, screen } from "@testing-library/react"

import { renderWithIntl } from "@/test/renderWithIntl"
import { testRules } from "@/test/assetRules"
import type { SourceRow } from "@/services/assetService"
import { DestinationPicker } from "./DestinationPicker"

const row = (source: string, count: number): SourceRow =>
  ({ source, kind: "user", count, description: "", enabled: true, editable: true, conflict: false })

function setup(destination = "brand") {
  const onChoose = vi.fn()
  renderWithIntl(
    <DestinationPicker
      destination={destination}
      isNew={destination !== "brand" && destination !== "photos"}
      newSource={null}
      sources={[row("brand", 12), row("photos", 3)]}
      allSources={["brand", "photos", "aws"]}
      rules={testRules()}
      disabledTarget={false}
      onChoose={onChoose}
    />,
    { locale: "ja" },
  )
  return onChoose
}

describe("DestinationPicker", () => {
  it("lists the own sources with their counts, the chosen one selected", () => {
    setup()
    fireEvent.click(screen.getByRole("button", { name: /brand/ }))
    const options = screen.getAllByRole("option")
    expect(options.map((o) => o.textContent)).toEqual(["brand12 件", "photos3 件", "新しいソース…"])
    expect(options[0].getAttribute("aria-selected")).toBe("true")
  })

  it("checks a new name against the rules and creates a valid one", () => {
    const onChoose = setup()
    fireEvent.click(screen.getByRole("button", { name: /brand/ }))
    fireEvent.click(screen.getByRole("option", { name: "新しいソース…" }))
    const input = screen.getByLabelText("新しいソースの名前")
    const create = screen.getByRole("button", { name: "作成" }) as HTMLButtonElement

    fireEvent.change(input, { target: { value: "Acme Icons" } })
    expect(screen.getByText(/英小文字・数字・「-」で 32 文字まで/)).toBeTruthy()
    expect(create.disabled).toBe(true)
    fireEvent.change(input, { target: { value: "aws" } })
    expect(screen.getByText("aws は予約された名前なので使えません")).toBeTruthy()
    fireEvent.change(input, { target: { value: "photos" } })
    expect(screen.getByText("photos はもうあるソースです")).toBeTruthy()

    fireEvent.change(input, { target: { value: "acme-photos" } })
    expect(create.disabled).toBe(false)
    fireEvent.keyDown(input, { key: "Enter" })
    expect(onChoose).toHaveBeenCalledWith("acme-photos")
  })

  it("names a destination that is not a source yet as new", () => {
    setup("acme-photos")
    expect(screen.getByRole("button", { name: /acme-photos/ }).textContent).toBe("新しいソースacme-photos")
  })
})
