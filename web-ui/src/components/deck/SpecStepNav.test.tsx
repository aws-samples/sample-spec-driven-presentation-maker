// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * The current tab's segment of the track is in the "here" colour whatever the state of its
 * step; how much of it is lit says how far the step is. A tab that is not current has no "here".
 */
import { describe, expect, it } from "vitest"
import { screen } from "@testing-library/react"
import fs from "fs"
import path from "path"
import { renderWithIntl } from "@/test/renderWithIntl"
import { SpecStepNav, type SpecTab } from "./SpecStepNav"

const TABS: Record<SpecTab, string> = { brief: "Brief", artDirection: "Art direction", outline: "Outline", slides: "Slides" }
const HERE = /(^|\s)(bg-here(\/\d+)?|step-track-here)(\s|$)/

/** A deck with a brief only: Brief is done, Art Direction is the first open step, the rest come later. */
function track(activeTab: SpecTab, tab: SpecTab, slideCount = 0) {
  const { unmount } = renderWithIntl(
    <SpecStepNav specs={{ brief: "# Brief", artDirection: null, outline: null }} activeTab={activeTab} onTabChange={() => {}} slideCount={slideCount} />,
  )
  const button = screen.getByRole("tab", { name: new RegExp(`^${TABS[tab]}`) }) // nosemgrep: detect-non-literal-regexp — test pattern from a fixed table of tab labels
  const found = { state: button.getAttribute("data-state"), track: button.querySelector("[data-track]")!.className }
  unmount()
  return found
}

describe("the spec navigation's track", () => {
  it.each([
    ["brief", "done", "bg-here"],
    ["artDirection", "next", "step-track-next step-track-here"],
    ["outline", "later", "bg-here/35"],
    ["slides", "later", "bg-here/35"],
  ] as const)("draws the current tab %s (%s) in here", (tab, state, classes) => {
    const found = track(tab, tab)
    expect(found.state).toBe(state)
    expect(found.track).toContain(classes)
    expect(found.track).toMatch(HERE)
  })

  it("draws a current Slides tab with slides in here, like the other three", () => {
    expect(track("slides", "slides", 3)).toMatchObject({ state: "done" })
    expect(track("slides", "slides", 3).track).toContain("bg-here")
  })

  it.each(["brief", "artDirection", "outline", "slides"] as const)("draws %s without here while another tab is current", (tab) => {
    const other = tab === "brief" ? "outline" : "brief"
    expect(track(other, tab).track).not.toMatch(HERE)
  })

  it("the half-lit segment takes its colour from the tab: here when current, the text colour otherwise", () => {
    const css = fs.readFileSync(path.resolve(process.cwd(), "src/app/globals.css"), "utf-8")
    expect(css).toMatch(/\.step-track-next \{\s*background: linear-gradient\(90deg, color-mix\(in oklab, var\(--step-track, var\(--foreground\)\) 55%, transparent\) 50%, color-mix\(in oklab, var\(--step-track, var\(--foreground\)\) 12%, transparent\) 50%\);\s*\}/)
    expect(css).toMatch(/\.step-track-here \{\s*--step-track: var\(--here\);\s*\}/)
  })
})
