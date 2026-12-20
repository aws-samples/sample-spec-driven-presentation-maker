// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
// @vitest-environment node

import { beforeEach, describe, expect, it, vi } from "vitest"

const { toast } = vi.hoisted(() => {
  const fn = Object.assign(vi.fn(() => "id-plain"), {
    success: vi.fn(() => "id-success"),
    error: vi.fn(() => "id-error"),
    dismiss: vi.fn(),
  })
  return { toast: fn }
})
vi.mock("sonner", () => ({ toast }))

import { sonnerNotify } from "./sonnerNotify"

type Options = {
  duration?: number
  action?: { label: string; onClick: () => void }
  onDismiss: () => void
  onAutoClose: () => void
}
const optionsOf = (mock: { mock: { calls: unknown[][] } }) => mock.mock.calls[0][1] as Options

describe("sonnerNotify", () => {
  beforeEach(() => { vi.clearAllMocks() })

  it.each([
    ["info", toast],
    ["success", toast.success],
    ["error", toast.error],
  ] as const)("a %s notice is the matching toast", (kind, show) => {
    sonnerNotify({ kind, text: "Saved" })
    expect(show).toHaveBeenCalledTimes(1)
    expect((show as unknown as { mock: { calls: unknown[][] } }).mock.calls[0][0]).toBe("Saved")
  })

  it("an error stays until it is closed; others keep sonner's time unless one is given", () => {
    sonnerNotify({ kind: "error", text: "Failed" })
    expect(optionsOf(toast.error).duration).toBe(Infinity)
    sonnerNotify({ kind: "info", text: "Note" })
    expect(optionsOf(toast).duration).toBeUndefined()
    sonnerNotify({ kind: "success", text: "Done", duration: 2000 })
    expect(optionsOf(toast.success).duration).toBe(2000)
  })

  it("an action keeps its label and runs when clicked", () => {
    const run = vi.fn()
    sonnerNotify({ kind: "error", text: "Failed", action: { label: "Retry", run } })
    const { action } = optionsOf(toast.error)
    expect(action?.label).toBe("Retry")
    action?.onClick()
    expect(run).toHaveBeenCalledTimes(1)
  })

  it("without an action the toast has none", () => {
    sonnerNotify({ kind: "info", text: "Note" })
    expect(optionsOf(toast).action).toBeUndefined()
  })

  it.each([
    ["its time runs out", (options: Options) => options.onAutoClose()],
    ["it is swiped away", (options: Options) => options.onDismiss()],
  ])("onClose is called once when %s, whatever follows", (_how, close) => {
    const onClose = vi.fn()
    const dismiss = sonnerNotify({ kind: "info", text: "Note", onClose })
    const options = optionsOf(toast)
    close(options)
    options.onDismiss()
    options.onAutoClose()
    dismiss()
    expect(onClose).toHaveBeenCalledTimes(1)
  })

  it("the returned function dismisses the toast and calls onClose once", () => {
    const onClose = vi.fn()
    const dismiss = sonnerNotify({ kind: "success", text: "Done", onClose })
    dismiss()
    expect(toast.dismiss).toHaveBeenCalledWith("id-success")
    optionsOf(toast.success).onDismiss()
    dismiss()
    expect(onClose).toHaveBeenCalledTimes(1)
  })
})
