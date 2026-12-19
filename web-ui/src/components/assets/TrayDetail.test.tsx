// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
import { describe, expect, it, vi } from "vitest"
import { fireEvent, screen } from "@testing-library/react"
import { useState } from "react"

import { renderWithIntl } from "@/test/renderWithIntl"
import { testRules } from "@/test/assetRules"
import { importRow } from "@/test/importRows"
import { assignKeys } from "@/lib/assets/keys"
import { TrayDetail } from "./TrayDetail"
import type { ImportRow } from "./importRow"
import type { RulesPayload } from "@/services/assetService"

const rules = testRules()

function Harness({ onStep, onBack, rules = testRules() }: { onStep: (dir: 1 | -1) => void; onBack: () => void; rules?: RulesPayload }) {
  const [row, setRow] = useState<ImportRow>(importRow(1, { fileName: "IMG_0125.jpg", stem: "IMG_0125", displayName: "IMG_0125", seq: 29 }))
  const key = assignKeys([row], [], rules.assetNamePattern).get(row.id)!
  return (
    <>
      <TrayDetail
        row={row}
        sequence={[row.id, "row-2"]}
        rowsById={new Map([[row.id, row], ["row-2", importRow(2)]])}
        referenceKey={key}
        autoTags={[]}
        pool={new Map()}
        kindWords={[{ value: "photo", words: ["photo", "写真"] }]}
        bgWords={[{ value: "dark", words: ["dark", "暗い背景"] }, { value: "light", words: ["light", "明るい背景"] }]}
        rules={rules}
        onChange={(change) => setRow((r) => ({ ...r, ...change }))}
        onStep={onStep}
        onJump={() => {}}
        onBack={onBack}
        onRemove={() => {}}
        onTagAdded={() => {}}
      />
      <output data-testid="state">{JSON.stringify({ name: row.displayName, kind: row.kind, background: row.background })}</output>
    </>
  )
}

const state = () => JSON.parse(screen.getByTestId("state").textContent!)

describe("TrayDetail", () => {
  it("saves the typed name, shows the key it makes and moves on with Enter", () => {
    const onStep = vi.fn()
    renderWithIntl(<Harness onStep={onStep} onBack={() => {}} />, { locale: "ja" })
    const name = screen.getByLabelText("名前")
    expect(document.activeElement).toBe(name)
    expect(screen.getByTestId("detail-key").textContent).toContain("img_0125")
    fireEvent.change(name, { target: { value: "チーム写真 全員" } })
    expect(state().name).toBe("チーム写真 全員")
    expect(screen.getByTestId("detail-key").textContent).toContain("asset-29")
    fireEvent.keyDown(name, { key: "Enter" })
    expect(onStep).toHaveBeenCalledWith(1)
    fireEvent.keyDown(name, { key: "Enter", shiftKey: true })
    expect(onStep).toHaveBeenCalledWith(-1)
  })

  it("clears the kind on a second press and makes both backgrounds 'both'", () => {
    renderWithIntl(<Harness onStep={() => {}} onBack={() => {}} />, { locale: "ja" })
    fireEvent.click(screen.getByRole("button", { name: "写真" }))
    expect(state().kind).toBe("photo")
    fireEvent.click(screen.getByRole("button", { name: "写真" }))
    expect(state().kind).toBe("")
    fireEvent.click(screen.getByRole("button", { name: "暗い背景" }))
    fireEvent.click(screen.getByRole("button", { name: "明るい背景" }))
    expect(state().background).toBe("both")
  })

  it("cuts the name to maxAliasLength", () => {
    renderWithIntl(<Harness onStep={() => {}} onBack={() => {}} rules={testRules({ maxAliasLength: 10 })} />, { locale: "ja" })
    const name = screen.getByLabelText("名前")
    expect(name.getAttribute("maxlength")).toBe("10")
    fireEvent.change(name, { target: { value: "チーム写真 全員 2024 年の春" } })
    expect(state().name).toBe("チーム写真 全員 2")
  })

  it("goes back to the list on Esc", () => {
    const onBack = vi.fn()
    renderWithIntl(<Harness onStep={() => {}} onBack={onBack} />, { locale: "ja" })
    fireEvent.keyDown(screen.getByLabelText("名前"), { key: "Escape" })
    expect(onBack).toHaveBeenCalled()
  })
})
