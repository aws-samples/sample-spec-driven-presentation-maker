// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * ToolCard.test.tsx — Tests for the work-ledger style ToolCard components.
 *
 * Verifies:
 * - 4 states: active, success, error, compact (muted)
 * - getDetail → getResultSummary transition
 * - Accessibility: role="status", aria-label, aria-live on completion
 * - Category→agent color mapping (marker presence)
 * - Active state shows cursor arrow + agent name tag
 * - Error state uses reserved red
 * - Compact shows small muted dot
 */

import { describe, it, expect } from "vitest"
import { renderWithIntl } from "@/test/renderWithIntl"
import { ToolCard, ToolCardCompact, TOOL_META, stripPrefix } from "./ToolCard"
import { DeckFormatProvider } from "./DeckFormatContext"

describe("ToolCard", () => {
  it("renders active state with cursor marker and agent name tag", () => {
    const { container } = renderWithIntl(
      <ToolCard name="write_slide" input={{ slide_id: "intro" }} isActive />
    )
    const el = container.querySelector("[role='status']") as HTMLElement
    expect(el).toBeTruthy()
    // aria-label should mention "Running"
    expect(el.getAttribute("aria-label")).toContain("Running")
    expect(el.getAttribute("aria-label")).toContain("Writing slide")
    expect(el.getAttribute("aria-label")).toContain("intro")
    // Active state renders the cursor on the continuous ledger rail.
    expect(el.classList.contains("ledger-row")).toBe(true)
    expect(container.querySelector(".ledger-marker")).toBeTruthy()
    expect(container.querySelector(".ledger-cursor.ledger-cursor-active")).toBeTruthy()
    // Concrete tool action complements the semantic category color.
    expect(container.querySelector("svg.lucide-pencil")).toBeTruthy()
    // Agent name tag should show "Content" (build category → Content agent)
    expect(el.textContent).toContain("Content")
  })

  it("renders success state with done dot and result summary", () => {
    const { container } = renderWithIntl(
      <ToolCard
        name="generate_pptx"
        input={{ path: "/deck/my-prez.pptx" }}
        status="success"
        result={{ s3Key: "s3://bucket/key" }}
      />
    )
    const el = container.querySelector("[role='status']") as HTMLElement
    expect(el).toBeTruthy()
    // Completed state
    expect(el.getAttribute("aria-label")).toContain("Completed")
    expect(el.getAttribute("aria-label")).toContain("Ready")
    // aria-live polite on completion
    expect(el.getAttribute("aria-live")).toBe("polite")
    // Done dot exists, no cursor arrow
    expect(container.querySelector(".ledger-cursor")).toBeNull()
    expect(container.querySelector(".ledger-marker .tool-check-enter")).toBeTruthy()
  })

  it("renders error state with red marker and error text", () => {
    const { container } = renderWithIntl(
      <ToolCard
        name="run_python"
        input={{ code: "print('hello')" }}
        status="error"
        result={{ error: "SyntaxError: unexpected token" }}
      />
    )
    const el = container.querySelector("[role='status']") as HTMLElement
    expect(el).toBeTruthy()
    expect(el.getAttribute("aria-label")).toContain("Failed")
    expect(el.getAttribute("aria-label")).toContain("SyntaxError")
    expect(el.textContent).toContain("SyntaxError")
  })

  it("shows input detail when active", () => {
    const { container } = renderWithIntl(
      <ToolCard name="search_icons" input={{ keyword: "chart" }} isActive />
    )
    const el = container.querySelector("[role='status']") as HTMLElement
    expect(el.textContent).toContain('"chart"')
  })

  it("shows search_assets queries when active", () => {
    const { container } = renderWithIntl(
      <ToolCard name="search_assets" input={{ queries: ["s3", "", "lambda"] }} isActive />
    )
    const el = container.querySelector("[role='status']") as HTMLElement
    expect(el.textContent).toContain('"s3 / lambda"')
  })

  it("shows search_assets tag_filter values when there are no queries", () => {
    const { container } = renderWithIntl(
      <ToolCard name="search_assets" input={{ queries: [], tag_filter: ["Compute", "Storage"] }} isActive />
    )
    const el = container.querySelector("[role='status']") as HTMLElement
    expect(el.textContent).toContain('"Compute / Storage"')
  })

  it("summarises a search_assets listing by its total", () => {
    const { container } = renderWithIntl(
      <ToolCard
        name="search_assets"
        input={{ tag_filter: "Compute" }}
        status="success"
        result={{ listing: { total: 42, items: [{ ref: "assets:aws/a", label: "A" }] } }}
      />
    )
    const el = container.querySelector("[role='status']") as HTMLElement
    expect(el.textContent).toContain("42 found")
  })

  it("shows result summary when complete", () => {
    const { container } = renderWithIntl(
      <ToolCard name="search_icons" input={{ keyword: "chart" }} status="success" result={{ results: [{}, {}, {}] }} />
    )
    const el = container.querySelector("[role='status']") as HTMLElement
    expect(el.textContent).toContain("3 found")
    expect(el.textContent).toContain("→")
    expect(el.querySelector("p")).toBeNull()
  })

  it("dispatches compose_slides to ComposeCard", () => {
    const { container } = renderWithIntl(
      <ToolCard name="compose_slides" input={{ purpose: "test" }} isActive />
    )
    // ComposeCard does not render the ledger-marker
    expect(container.querySelector(".ledger-marker")).toBeNull()
  })

  it("dispatches message_composer to a composer note", () => {
    const { container, getByRole } = renderWithIntl(
      <ToolCard name="message_composer" input={{ group: 2, text: "Use blue." }} isActive />
    )
    expect(container.querySelector(".ledger-marker")).toBeNull()
    expect(getByRole("note").textContent).toContain("To composer 2")
    expect(getByRole("note").textContent).toContain("Use blue.")
    expect(getByRole("note").textContent).not.toContain("Not delivered")
  })

  it("marks a message_composer that did not reach a composer", () => {
    const { container } = renderWithIntl(
      <ToolCard name="message_composer" input={{ group: 2, text: "Use blue." }} status="error" />
    )
    expect(container.querySelector("[role='note']")?.textContent).toContain("Not delivered")
  })

  it("marks the Local server's not-delivered message_composer (its toolResult as compose-run.ts sends it)", () => {
    // Local: the run's toolResult for a message no composer took ({message: "Not delivered"}, status error).
    const { container } = renderWithIntl(
      <ToolCard name="message_composer" input={{ group: 1, text: "Use the title 'Steered title'." }} status="error" result={{ message: "Not delivered" }} />
    )
    const note = container.querySelector("[role='note']")
    expect(note?.getAttribute("aria-label")).toBe("Message with composer 1")
    expect(note?.textContent).toContain("Not delivered")
    expect(note?.textContent).toContain("Steered title")
  })

  it("does not set aria-live on active (not yet complete)", () => {
    const { container } = renderWithIntl(
      <ToolCard name="get_deck" input={{ deck_id: "x" }} isActive />
    )
    const el = container.querySelector("[role='status']") as HTMLElement
    expect(el.getAttribute("aria-live")).toBeNull()
  })
})

describe("ToolCardCompact", () => {
  it("renders with muted dot and label", () => {
    const { container } = renderWithIntl(
      <ToolCardCompact name="get_deck" input={{ deck_id: "abc123" }} />
    )
    const el = container.querySelector(".ledger-compact")
    expect(el).toBeTruthy()
    expect(el!.textContent).toContain("Loading deck")
  })

  it("shows truncated detail for long inputs", () => {
    const { container } = renderWithIntl(
      <ToolCardCompact name="read_reference" input={{ path: "/very/long/path/to/some/reference/file.md" }} />
    )
    const el = container.querySelector(".ledger-compact")
    expect(el!.textContent).toContain("file.md")
  })

  it("labels message_composer in English and Japanese", () => {
    expect(renderWithIntl(<ToolCardCompact name="message_composer" />).container.textContent).toContain("Messaging a composer")
    expect(renderWithIntl(<ToolCardCompact name="message_composer" />, { locale: "ja" }).container.textContent).toContain("コンポーザーに連絡")
  })

  it("renders small muted dot marker with agent color", () => {
    const { container } = renderWithIntl(
      <ToolCardCompact name="run_python" input={{}} />
    )
    // The muted dot marker
    const dot = container.querySelector(".ledger-compact span[aria-hidden='true']") as HTMLElement
    expect(dot).toBeTruthy()
    // compute → Layout color
    expect(dot.style.background).toContain("--agent-layout")
  })
})

describe("stripPrefix", () => {
  it("strips spec_driven_presentation_maker_ prefix", () => {
    expect(stripPrefix("spec_driven_presentation_maker_run_python")).toBe("run_python")
  })
  it("leaves non-prefixed names unchanged", () => {
    expect(stripPrefix("write_slide")).toBe("write_slide")
  })
})

describe("TOOL_META", () => {
  it("maps all categories correctly to agents", () => {
    expect(TOOL_META.write_slide.category).toBe("build")
    expect(TOOL_META.search_icons.category).toBe("explore")
    expect(TOOL_META.generate_pptx.category).toBe("produce")
    expect(TOOL_META.run_python.category).toBe("compute")
    expect(TOOL_META.hearing.category).toBe("hearing")
  })
})

describe("generate_pptx label", () => {
  it("says Finalizing HTML deck when the open deck is HTML", () => {
    const { container } = renderWithIntl(
      <DeckFormatProvider value="html"><ToolCard name="generate_pptx" input={{}} isActive /></DeckFormatProvider>
    )
    expect(container.textContent).toContain("Finalizing HTML deck")
    const compact = renderWithIntl(
      <DeckFormatProvider value="html"><ToolCardCompact name="generate_pptx" /></DeckFormatProvider>
    )
    expect(compact.container.textContent).toContain("Finalizing HTML deck")
  })

  it("says Finalizing HTML deck when the result is HTML", () => {
    const { container } = renderWithIntl(
      <ToolCard name="spec_driven_presentation_maker_generate_pptx" input={{}} status="success"
        result={{ status: "completed", outputFormat: "html" }} />
    )
    expect(container.textContent).toContain("Finalizing HTML deck")
  })

  it("says Generating PPTX otherwise", () => {
    const { container } = renderWithIntl(
      <DeckFormatProvider value="pptx"><ToolCard name="generate_pptx" input={{}} isActive /></DeckFormatProvider>
    )
    expect(container.textContent).toContain("Generating PPTX")
    expect(container.textContent).not.toContain("Finalizing HTML deck")
    const plain = renderWithIntl(<ToolCardCompact name="generate_pptx" />)
    expect(plain.container.textContent).toContain("Generating PPTX")
  })
})
