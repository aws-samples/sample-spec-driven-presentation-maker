// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0

import { describe, expect, it, vi } from "vitest"
import { PORT_SETS, memoryPorts } from "./memoryPorts"

const submission = { note: null, comments: [{ name: "A", slide: "intro", rect: [0, 0, 10, 10] as [number, number, number, number], text: "bigger" }] }

describe("memoryPorts: the two sets of ports the surface is tested with", () => {
  it("the Web UI's set has every port; tellChat resolves `sent`", async () => {
    const webui = memoryPorts.webui()
    expect(webui.ports.storage).toBe(webui.storage)
    expect(webui.storage).toBeDefined()
    expect(webui.agent).toEqual({ busy: false, phase: null })
    expect(webui.ports.openLink).toBeTypeOf("function")
    expect(webui.ports.operations?.downloads?.map((d) => d.id)).toEqual(["pptx", "pptx-without-notes"])
    await expect(webui.ports.tellChat!({ text: "hello" })).resolves.toBe("sent")
  })

  it("a view's set has no storage, no agent state, no openLink and no downloads; tellChat resolves `handed`", async () => {
    const view = memoryPorts.view()
    expect(view.ports.storage).toBeUndefined()
    expect(view.storage).toBeUndefined()
    expect(view.agent).toBeUndefined()
    expect(view.ports.openLink).toBeUndefined()
    expect(view.ports.operations?.downloads).toBeUndefined()
    await expect(view.ports.tellChat!({ text: "hello" })).resolves.toBe("handed")
  })

  describe.each(PORT_SETS)("$name", ({ make }) => {
    it("records what was submitted and answers with an id and the chat message", async () => {
      const set = make()
      const created = await set.ports.submitComments!(submission)
      expect(created.message).toBe(`[review:${created.id}]`)
      expect(set.submissions).toEqual([submission])
      expect(set.calls).toEqual([{ port: "submitComments", args: [submission] }])
    })

    it("a refusal rejects once with its message; the next call goes through", async () => {
      const set = make()
      set.refuseSubmit("boom")
      await expect(set.ports.submitComments!(submission)).rejects.toThrow("boom")
      await expect(set.ports.submitComments!(submission)).resolves.toMatchObject({ id: expect.any(String) })
      set.refuseTellChat("the chat is busy")
      await expect(set.ports.tellChat!({ text: "x" })).rejects.toThrow("the chat is busy")
      expect(set.told).toEqual([])
    })

    it("tellChat can be held back, and its turn failed afterwards", async () => {
      const set = make()
      const release = set.holdTellChat()
      const onTurnFailed = vi.fn()
      let delivered = false
      const telling = set.ports.tellChat!({ text: "do it" }, { onTurnFailed }).then(() => { delivered = true })
      await Promise.resolve()
      expect(delivered).toBe(false)
      release()
      await telling
      expect(set.told).toEqual([{ text: "do it" }])
      set.failTurn()
      set.failTurn()
      expect(onTurnFailed).toHaveBeenCalledTimes(1)
    })

    it("a slide has no preview until the test gives it one", async () => {
      const set = make()
      await expect(set.ports.loadSlide("intro", "s1")).resolves.toEqual({ kind: "none", reason: "no-preview" })
      set.slides.set("intro", { kind: "image", stamp: "s1", src: "data:image/png;base64," })
      await expect(set.ports.loadSlide("intro", "s1")).resolves.toMatchObject({ kind: "image" })
    })
  })
})
