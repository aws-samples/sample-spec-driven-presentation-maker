// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * The surface's one frame: it hears only its own window, posts only to its own window, and
 * draws the sandbox it is given.
 */

import { createRef } from "react"
import { afterEach, describe, expect, it, vi } from "vitest"
import { act, fireEvent, render, screen } from "@testing-library/react"
import { SandboxFrame, type Sandbox, type SandboxFrameHandle } from "./SandboxFrame"

function message(data: unknown, source: Window | null) {
  act(() => { window.dispatchEvent(new MessageEvent("message", { data, source })) })
}

describe("SandboxFrame", () => {
  afterEach(() => { vi.restoreAllMocks() })

  it.each<Sandbox>(["", "allow-scripts", "allow-scripts allow-popups allow-popups-to-escape-sandbox"])(
    "draws the sandbox %j as it is given",
    (sandbox) => {
      render(<SandboxFrame sandbox={sandbox} src="https://example.com/a.html" title="Frame" />)
      expect(screen.getByTitle("Frame").getAttribute("sandbox")).toBe(sandbox)
    },
  )

  it("takes a document or a URL, with the attributes it is given", () => {
    render(<>
      <SandboxFrame sandbox="" srcDoc="<p>hi</p>" title="Doc" />
      <SandboxFrame sandbox="" src="https://example.com/a.html" title="Url" allow="fullscreen *" referrerPolicy="no-referrer" />
    </>)
    const doc = screen.getByTitle("Doc")
    expect(doc.getAttribute("srcdoc")).toBe("<p>hi</p>")
    expect(doc.hasAttribute("src")).toBe(false)
    const url = screen.getByTitle("Url")
    expect(url.getAttribute("src")).toBe("https://example.com/a.html")
    expect(url.hasAttribute("srcdoc")).toBe(false)
    expect(url.getAttribute("allow")).toBe("fullscreen *")
    expect(url.getAttribute("referrerpolicy")).toBe("no-referrer")
  })

  it("passes on what its own window posts, and nothing from another window", () => {
    const heard = vi.fn()
    render(<SandboxFrame sandbox="allow-scripts" src="https://example.com/a.html" title="Frame" onMessage={heard} />)
    const own = (screen.getByTitle("Frame") as HTMLIFrameElement).contentWindow!

    message("from the host", window)
    message("from nowhere", null)
    expect(heard).not.toHaveBeenCalled()

    message("from the frame", own)
    expect(heard).toHaveBeenCalledTimes(1)
    expect(heard).toHaveBeenCalledWith("from the frame")
  })

  it("does not hear another frame on the page", () => {
    const heard = vi.fn()
    render(<>
      <SandboxFrame sandbox="allow-scripts" src="https://example.com/a.html" title="Frame" onMessage={heard} />
      <SandboxFrame sandbox="allow-scripts" src="https://example.com/b.html" title="Block" />
    </>)
    message("from the block", (screen.getByTitle("Block") as HTMLIFrameElement).contentWindow)
    expect(heard).not.toHaveBeenCalled()
  })

  it("posts a string to its own window with \"*\", focuses and goes full screen", () => {
    const handle = createRef<SandboxFrameHandle>()
    const loaded = vi.fn()
    render(<SandboxFrame ref={handle} sandbox="allow-scripts" src="https://example.com/a.html" title="Frame" onLoad={loaded} />)
    const frame = screen.getByTitle("Frame") as HTMLIFrameElement
    const post = vi.spyOn(frame.contentWindow!, "postMessage").mockImplementation(() => {})
    const hostPost = vi.spyOn(window, "postMessage").mockImplementation(() => {})

    handle.current!.post("{\"method\":\"next\"}")
    expect(post).toHaveBeenCalledWith("{\"method\":\"next\"}", "*")
    expect(hostPost).not.toHaveBeenCalled()

    handle.current!.focus()
    expect(document.activeElement).toBe(frame)

    const full = vi.fn().mockResolvedValue(undefined)
    frame.requestFullscreen = full
    handle.current!.requestFullscreen()
    expect(full).toHaveBeenCalled()

    fireEvent.load(frame)
    expect(loaded).toHaveBeenCalledTimes(1)
  })
})
