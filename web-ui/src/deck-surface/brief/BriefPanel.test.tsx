// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * The Brief tab on a brief as an agent really writes one: the fixture is the BRIEF of
 * tests/test_mcp_apps_view_brief_browser.py, and the cases below are that file's rules
 * (TestTheBriefAsItIsWritten, TestWordsThatMeetAcrossAWrap), read off the DOM the same way.
 */

import { describe, expect, it, vi } from "vitest"
import { fireEvent, screen } from "@testing-library/react"
import fs from "fs"
import path from "path"
import { renderWithIntl } from "@/test/renderWithIntl"
import { PORT_SETS } from "@/deck-surface/testing/memoryPorts"
import { BriefPanel } from "./BriefPanel"

const BRIEF = fs.readFileSync(path.resolve(process.cwd(), "src/deck-surface/testing/fixtures/brief-far1.md"), "utf-8")
const URL_IN_TEXT = "https://arxiv.invalid/abs/2612.06623.very.long.identifier.that.cannot.break"
const BLOG = "https://far.amazon.invalid/blog/far-1-base/"

const WRAPPED_AT_MARKS = `# Brief

## Latin

Use the \`foo\`
tool and **bold**
text here.

Read it with
\`cat\` first, then ~~drop~~
it.

- Call the \`tool\`
  again later.

## Japanese

日本語の文が**強調**
で終わる。設定は \`fast\`
にする。
`

function mount(brief: string | null = BRIEF, props: Partial<Parameters<typeof BriefPanel>[0]> = {}) {
  const view = renderWithIntl(<BriefPanel brief={brief} approved={false} busy={false} {...props} />)
  const doc = view.container.querySelector("article[data-brief]")
  const all = (selector: string) => [...(doc?.querySelectorAll(selector) ?? [])]
  return { ...view, doc, all, text: (selector: string) => all(selector)[0]?.textContent ?? null }
}

describe("the brief as it is written", () => {
  it("a paragraph wrapped over two lines is one paragraph", () => {
    const { all, text } = mount()
    // Three paragraphs are written: the audience over two lines, the bare URL, the link.
    expect(all(":scope > p")).toHaveLength(3)
    expect(text(":scope > p")).toContain("知りたい。画面共有で")
  })

  it("a list item wrapped over two lines is one item", () => {
    const { all, text } = mount()
    expect(all("ol")).toHaveLength(2)
    expect(all("ol li")).toHaveLength(4)
    expect(text("ol li")).toContain("知覚と理解の基盤モデルである")
  })

  it("a numbered list that resumes counts from its own number", () => {
    const lists = mount().all("ol")
    expect(lists.at(-1)?.getAttribute("start")).toBe("4")
    expect(lists[0].getAttribute("start")).toBeNull()
  })

  it("a mark the wrap split in two is still one mark", () => {
    const { all, doc } = mount()
    expect(all("strong")).toHaveLength(2)
    expect(doc?.textContent).not.toContain("**")
  })

  it("code inside a bold phrase is code", () => {
    const { all } = mount()
    expect(all("strong code")).toHaveLength(3)
    expect(all("strong").map((node) => node.textContent).join("")).not.toContain("`")
  })

  it("a quote wrapped over two lines is one paragraph", () => {
    const { all } = mount()
    expect(all("blockquote")).toHaveLength(1)
    expect(all("blockquote p")).toHaveLength(1)
  })

  it("writing under a bullet stays inside that bullet", () => {
    const { all, text } = mount()
    expect(all("ul")).toHaveLength(1)
    expect(all("ul > li")).toHaveLength(2)
    expect(all("ul > li p")).toHaveLength(1)
    expect(text("ul > li p")).toContain("リハーサルで")
  })

  it("a table of asset paths scrolls in its own box, and its code may break anywhere", () => {
    const { all } = mount()
    const box = all("[data-table-box]")
    expect(box).toHaveLength(1)
    expect(box[0].className).toContain("overflow-x-auto")
    expect(box[0].querySelector("td code")?.className).toContain("wrap-anywhere")
  })
})

describe("words that meet across a wrap", () => {
  const texts = () => mount(WRAPPED_AT_MARKS).all("p, li").map((node) => node.textContent)

  it("a line that ends in a mark keeps its space", () => {
    expect(texts()[0]).toBe("Use the foo tool and bold text here.")
  })

  it("a line that starts with a mark keeps its space", () => {
    expect(texts()[1]).toBe("Read it with cat first, then drop it.")
  })

  it("a list item wrapped after a mark keeps its space", () => {
    expect(texts()[2]).toBe("Call the tool again later.")
  })

  it("Japanese lines join with nothing between them", () => {
    expect(texts()[3]).toBe("日本語の文が強調で終わる。設定は fastにする。")
  })
})

describe.each(PORT_SETS)("links ($name ports)", ({ name, make }) => {
  it(name === "webui" ? "a link opens through openLink" : "a link keeps its label and its address as text", () => {
    const m = make()
    const { text, all } = mount(BRIEF, { openLink: m.ports.openLink })
    if (m.ports.openLink) {
      fireEvent.click(screen.getByRole("button", { name: "FAR blog" }))
      expect(m.calls.filter((call) => call.port === "openLink").map((call) => call.args[0])).toEqual([BLOG])
      expect(all("[data-link-url]")).toHaveLength(0)
    } else {
      expect(text("[data-link-label]")).toBe("FAR blog")
      expect(text("[data-link-url]")).toBe(BLOG)
      // A bare address is its own label: shown once, and nothing to press.
      expect(all("[data-link-label]")).toHaveLength(1)
      expect(text(":scope > p:nth-of-type(2)")).toBe(`論文は ${URL_IN_TEXT} にある。`)
      expect(all("button")).toHaveLength(0)
    }
  })

  it("only http, https and mailto links are links; raw HTML is its text", () => {
    const m = make()
    const { doc, all } = mount("[run](javascript:alert(1)) <b onclick=x>bold</b>\n\n<div onclick=x>block</div>\n", { openLink: m.ports.openLink })
    expect(all("button")).toHaveLength(0)
    expect(all("b, div")).toHaveLength(0)
    expect(doc?.textContent).toContain("run <b onclick=x>bold</b>")
    expect(doc?.textContent).toContain("<div onclick=x>block</div>")
    expect(doc?.textContent).not.toContain("javascript:")
  })
})

describe("what a brief is written with", () => {
  it("[MUST], [MUST NOT] and [PREFER] are chips; another bracket is text", () => {
    const { all, doc } = mount("- [MUST] one [MUST NOT] two [PREFER] three [MAY] four\n")
    expect(all("[role=img]").map((node) => node.getAttribute("aria-label"))).toEqual(["MUST", "MUST NOT", "PREFER"])
    expect(all("[aria-label='MUST NOT']")[0].className).toContain("requirement-must-not")
    expect(doc?.textContent).toContain("[MAY] four")
  })

  it("a HEX colour in text, in a table and as code has a swatch", () => {
    const { all } = mount("Ground #FF9900 here.\n\n| Name | Value |\n|---|---|\n| Ink | #fff |\n\nCode `#123456`.\n")
    expect(all("[role=img]").map((node) => node.getAttribute("aria-label"))).toEqual(["Colour #FF9900", "Colour #fff", "Colour #123456"])
  })

  it("a table whose header names materials is a materials table, its first column the name", () => {
    const materials = mount("| Material | Use |\n|---|---|\n| Logo | cover |\n").all("table")[0]
    expect(materials.hasAttribute("data-materials")).toBe(true)
    expect(materials.querySelector("td")?.className).toContain("font-medium")
    const plain = mount("| Step | Who |\n|---|---|\n| 1 | me |\n").all("table")[0]
    expect(plain.hasAttribute("data-materials")).toBe(false)
  })

  it("a top-level item that opens with ⚠ or ! is a caution, not an item", () => {
    const { all } = mount("- first\n- ⚠ watch the contrast\n- ! no logos\n- last\n")
    const cautions = all("[data-caution]")
    expect(cautions.map((node) => node.textContent)).toEqual(["⚠watch the contrast", "!no logos"])
    expect(all("ul")).toHaveLength(2)
  })
})

describe("the brief's tab", () => {
  it("names the file, its lines and whether it is approved", () => {
    const pending = mount()
    expect(pending.container.textContent).toContain("specs/brief.md")
    expect(pending.container.textContent).toContain(`${BRIEF.split("\n").length} lines`)
    expect(pending.container.textContent).toContain("Pending approval")
    pending.unmount()
    expect(mount(BRIEF, { approved: true }).container.textContent).toContain("Approved")
  })

  it("lists the headings when there are two or more, and a heading pressed is scrolled to", () => {
    const { container } = mount()
    const nav = screen.getByRole("navigation", { name: "In this brief" })
    const buttons = [...nav.querySelectorAll("button")].map((button) => button.textContent)
    expect(buttons).toEqual(["聴き手と場", "見終わったあとに信じていてほしいこと", "このデッキの形", "Assets"])
    const scroller = container.querySelector("[data-brief-panel]") as HTMLElement
    const heads = container.querySelectorAll("article h2")
    vi.spyOn(scroller, "getBoundingClientRect").mockReturnValue({ top: 100 } as DOMRect)
    vi.spyOn(heads[2], "getBoundingClientRect").mockReturnValue({ top: 700 } as DOMRect)
    fireEvent.click(screen.getByRole("button", { name: "このデッキの形" }))
    expect(scroller.scrollTop).toBe(592)
  })

  it("has no list for a brief of one heading", () => {
    mount("# Brief\n\n## Only\n\ntext\n")
    expect(screen.queryByRole("navigation")).toBeNull()
  })

  it("headings are the document's sizes in the document's face", () => {
    const { text, doc } = mount()
    expect(text("h1")).toBe("Brief: FAR-1")
    expect(doc?.querySelector("h1")?.className).toMatch(/\btext-xl\b.*\bfont-semibold\b/)
    expect(doc?.querySelector("h2")?.className).toMatch(/\btext-base\b/)
    expect(mount("### Three\n").doc?.querySelector("h3")?.className).toMatch(/\btext-sm\b/)
    expect(doc?.querySelector("h2")?.className).toContain("surface-heading")
  })

  it("no brief yet; while the agent works, it is being written", () => {
    const idle = mount(null)
    expect(idle.container.textContent).toBe("No brief yet")
    idle.unmount()
    mount(null, { busy: true })
    expect(screen.getByRole("status").textContent).toContain("Drafting the brief…")
  })

  it("speaks Japanese", () => {
    renderWithIntl(<BriefPanel brief={null} approved={false} busy={false} />, { locale: "ja" })
    expect(screen.getByText("ブリーフはまだありません")).toBeTruthy()
  })
})
