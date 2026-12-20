// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0

import { describe, expect, it } from "vitest"
import { act, fireEvent, screen, waitFor, within } from "@testing-library/react"
import { renderWithIntl } from "@/test/renderWithIntl"
import { PORT_SETS, type MemoryPorts } from "@/deck-surface/testing/memoryPorts"
import type { ArtDirection, DeckSnapshot, StyleParts, StyleSummary } from "@/deck-surface/ports"
import { NoticeProvider } from "@/deck-surface/ui/Notice"
import { ArtPanel, type ArtPanelProps } from "./ArtPanel"

const PARTS: StyleParts = { head: "<style>.slide{color:red}</style>", prelude: "", slides: ["<div class=\"slide\">one</div>", "<div class=\"slide\">two</div>"] }
const STYLES: StyleSummary[] = [
  { name: "lumina", description: "Bright", source: "builtin", cover: "<p>cover of lumina</p>" },
  { name: "mine", description: "", source: "user" },
]

function snapshot(change: Partial<DeckSnapshot> = {}): DeckSnapshot {
  return {
    deckId: "d1", title: "Deck", location: null, owner: null, format: "pptx", slideSize: { width: 1920, height: 1080 }, slideShape: null,
    brief: null, outline: null, artDirection: null, template: null, slides: [], check: null, previewEnvironment: null, scriptWarnings: [], htmlDeck: null,
    ...change,
  }
}

const frames = (root: ParentNode = document) => [...root.querySelectorAll("iframe")]
const calls = (m: MemoryPorts, port: string) => m.calls.filter((call) => call.port === port).map((call) => call.args)
/** The panel, without the surface's live regions (which repeat each notice's words). */
const panel = () => document.querySelector<HTMLElement>("[data-art-panel]")!
const notices = () => [...document.querySelectorAll<HTMLElement>("[data-surface='notice'] span")].map((span) => span.textContent)

describe.each(PORT_SETS)("ArtPanel ($name ports)", ({ make }) => {
  function mount(props: Partial<ArtPanelProps> = {}, setup?: (m: MemoryPorts) => void) {
    const m = make()
    m.ports.listStyles = async () => { m.calls.push({ port: "listStyles", args: [] }); return STYLES }
    m.ports.loadStyle = async (name) => { m.calls.push({ port: "loadStyle", args: [name] }); return PARTS }
    setup?.(m)
    const base: ArtPanelProps = { snapshot: snapshot(), ports: m.ports, busy: false, active: true, ...props }
    const view = renderWithIntl(<NoticeProvider><ArtPanel {...base} /></NoticeProvider>)
    const rerender = (change: Partial<ArtPanelProps>) => view.rerender(<NoticeProvider><ArtPanel {...base} {...change} /></NoticeProvider>)
    return { ...view, m, rerender }
  }
  const slidesArt = (m: MemoryPorts, parts = PARTS) => {
    m.ports.loadArtDirection = async (stamp): Promise<ArtDirection> => { m.calls.push({ port: "loadArtDirection", args: [stamp] }); return { kind: "slides", stamp, parts } }
  }

  describe("the deck's style", () => {
    it("is its sample slides, numbered, one column at most 896 px wide, each in a sandbox=\"\" frame of its own document", async () => {
      const { container } = mount({ snapshot: snapshot({ artDirection: "s1" }) }, slidesArt)
      await waitFor(() => expect(frames()).toHaveLength(2))
      const list = container.querySelector("ol[data-style-slides='fill']")!
      expect(list.className).toContain("max-w-[896px]")
      expect(list.className).toContain("gap-[22px]")
      expect(list.querySelector("li")?.className).toContain("grid-cols-[36px_minmax(0,1fr)]")
      expect([...list.querySelectorAll("li > span")].map((n) => n.textContent)).toEqual(["1", "2"])
      for (const frame of frames()) {
        expect(frame.getAttribute("sandbox")).toBe("")
        expect(frame.getAttribute("tabindex")).toBe("-1")
        expect(frame.className).toContain("pointer-events-none")
        expect(frame.hasAttribute("src")).toBe(false)
      }
      expect(frames()[1].getAttribute("srcdoc")).toContain("<div class=\"slide\">two</div>")
      expect(frames()[1].getAttribute("srcdoc")).toContain(".slide{color:red}")
      expect(screen.getByText("2 sample slides")).toBeTruthy()
      expect(screen.getByRole("button", { name: "Change style" })).toBeTruthy()
    })

    it("in an inline view the samples are a grid whose size follows data-layout", async () => {
      const { container } = mount({ snapshot: snapshot({ artDirection: "s1" }), placement: "content" }, slidesArt)
      await waitFor(() => expect(frames()).toHaveLength(2))
      const list = container.querySelector("ol[data-style-slides='content']")!
      expect(list.className).toContain("grid-cols-1")
      expect(list.className).toContain("group-data-[layout=compact]/surface:@min-[500px]/surface:grid-cols-2")
      expect(list.className).toContain("group-data-[layout=compact]/surface:@min-[732px]/surface:grid-cols-3")
      expect(list.className).toContain("group-data-[layout=compact]/surface:@min-[964px]/surface:grid-cols-4")
      expect(list.className).toContain("group-data-[layout=wide]/surface:grid-cols-[repeat(auto-fill,minmax(480px,1fr))]")
    })

    it("an art direction of the older form is a document", async () => {
      const { container } = mount({ snapshot: snapshot({ artDirection: "s1" }) }, (m) => {
        m.ports.loadArtDirection = async (stamp) => ({ kind: "markdown", stamp, text: "# Style\n\n- [MUST] dark ground #101010\n" })
      })
      await waitFor(() => expect(container.querySelector("article[data-art-markdown] h1")?.textContent).toBe("Style"))
      expect(screen.getByRole("img", { name: "MUST" })).toBeTruthy()
      expect(screen.getByRole("img", { name: "Colour #101010" })).toBeTruthy()
      expect(frames()).toHaveLength(0)
    })

    it("is read when the tab is shown and again when its stamp changes while it is", async () => {
      const { m, rerender } = mount({ snapshot: snapshot({ artDirection: "s1" }), active: false }, slidesArt)
      await act(async () => {})
      expect(calls(m, "loadArtDirection")).toEqual([])
      rerender({ snapshot: snapshot({ artDirection: "s1" }), active: true })
      await waitFor(() => expect(calls(m, "loadArtDirection")).toEqual([["s1"]]))
      rerender({ snapshot: snapshot({ artDirection: "s1" }), active: false })
      rerender({ snapshot: snapshot({ artDirection: "s1" }), active: true })
      rerender({ snapshot: snapshot({ artDirection: "s2" }), active: true })
      await waitFor(() => expect(calls(m, "loadArtDirection")).toEqual([["s1"], ["s2"]]))
    })

    it("a failed read shows why and Retry, and is not read again until Retry or the tab is shown again", async () => {
      let fail = true
      const { m, rerender } = mount({ snapshot: snapshot({ artDirection: "s1" }) }, (m) => {
        m.ports.loadArtDirection = async (stamp) => {
          m.calls.push({ port: "loadArtDirection", args: [stamp] })
          if (fail) throw new Error("The bucket said no")
          return { kind: "slides", stamp, parts: PARTS }
        }
      })
      const alert = await within(panel()).findByRole("alert")
      expect(alert.textContent).toContain("Couldn't read the art direction")
      expect(alert.textContent).toContain("The bucket said no")
      rerender({ snapshot: snapshot({ artDirection: "s1" }), busy: true })
      await act(async () => {})
      expect(calls(m, "loadArtDirection")).toHaveLength(1)
      fireEvent.click(screen.getByRole("button", { name: "Retry" }))
      await waitFor(() => expect(calls(m, "loadArtDirection")).toHaveLength(2))
      rerender({ snapshot: snapshot({ artDirection: "s1" }), active: false })
      fail = false
      rerender({ snapshot: snapshot({ artDirection: "s1" }), active: true })
      await waitFor(() => expect(frames()).toHaveLength(2))
      expect(calls(m, "loadArtDirection")).toHaveLength(3)
    })
  })

  describe("the gallery", () => {
    it("opens when the deck has no style yet: two columns, three when the surface is wide, six empty boxes while it is read", async () => {
      let release = () => {}
      const { container, m } = mount({}, (m) => {
        m.ports.listStyles = () => new Promise((resolve) => {
          m.calls.push({ port: "listStyles", args: [] })
          release = () => resolve(STYLES)
        })
      })
      const loading = container.querySelector("[data-gallery]")!
      expect(loading.children).toHaveLength(7)
      expect(loading.className).toMatch(/\bgrid-cols-2\b/)
      expect(loading.className).toContain("group-data-[layout=wide]/surface:grid-cols-3")
      expect(loading.className).toMatch(/\bgap-4\b/)
      await act(async () => { release() })
      await waitFor(() => expect(container.querySelectorAll("[data-style-card]")).toHaveLength(2))
      expect(calls(m, "listStyles")).toHaveLength(1)
      expect(screen.getByRole("button", { name: "Preview the lumina style" })).toBeTruthy()
      expect(screen.getByText("Custom")).toBeTruthy()
    })

    it("a card without a cover asks for the style once it is in view, and shows its first slide", async () => {
      const { m } = mount()
      await waitFor(() => expect(calls(m, "loadStyle")).toEqual([["mine"]]))
      await waitFor(() => expect(frames()).toHaveLength(2))
      expect(frames().map((frame) => frame.getAttribute("sandbox"))).toEqual(["", ""])
      expect(frames()[1].getAttribute("srcdoc")).toContain("one")
      expect(frames()[1].getAttribute("srcdoc")).not.toContain("two")
    })

    it("a list that cannot be read says why, and Retry reads it again", async () => {
      let fail = true
      const { m } = mount({}, (m) => {
        m.ports.listStyles = async () => {
          m.calls.push({ port: "listStyles", args: [] })
          if (fail) throw new Error("offline")
          return STYLES
        }
      })
      expect((await within(panel()).findByRole("alert")).textContent).toContain("offline")
      fail = false
      fireEvent.click(screen.getByRole("button", { name: "Retry" }))
      await waitFor(() => expect(calls(m, "listStyles")).toHaveLength(2))
      await screen.findByRole("button", { name: "Preview the lumina style" })
    })

    it("a card opens its preview; Select hands the name to the chat, and inserted shows nothing", async () => {
      // Inserted is the Web UI's answer; the view's ports answer handed (the next case).
      const { m, container } = mount({}, (m) => {
        m.ports.chooseStyle = async (name) => { m.calls.push({ port: "chooseStyle", args: [name] }); return "inserted" }
      })
      fireEvent.click(await screen.findByRole("button", { name: "Preview the lumina style" }))
      await waitFor(() => expect(container.querySelector("ol[data-style-slides]")?.children).toHaveLength(2))
      expect(calls(m, "loadStyle")).toContainEqual(["lumina"])
      fireEvent.click(screen.getByRole("button", { name: "Select" }))
      await waitFor(() => expect(calls(m, "chooseStyle")).toEqual([["lumina"]]))
      expect(container.querySelector("[data-art-panel]")?.getAttribute("data-art-panel")).toBe("gallery")
      expect(screen.queryByRole("status", { name: /chat/ })).toBeNull()
      expect(document.body.textContent).not.toContain("Passed to the chat")
    })

    it("a choice handed to the chat says so; one the chat refused says why", async () => {
      const { m } = mount({}, (m) => {
        m.ports.chooseStyle = async (name) => { m.calls.push({ port: "chooseStyle", args: [name] }); return "handed" }
      })
      fireEvent.click(await screen.findByRole("button", { name: "Preview the lumina style" }))
      fireEvent.click(screen.getByRole("button", { name: "Select" }))
      await waitFor(() => expect(notices()).toContain("Passed to the chat"))
      m.ports.chooseStyle = async () => { throw new Error("The chat is busy.") }
      fireEvent.click(await screen.findByRole("button", { name: "Preview the lumina style" }))
      fireEvent.click(screen.getByRole("button", { name: "Select" }))
      await waitFor(() => expect(notices()).toContain("Couldn't pass it to the chat. The chat is busy."))
    })

    it("Esc steps back: from the preview to the gallery, from the gallery to the deck's style", async () => {
      const { container } = mount({ snapshot: snapshot({ artDirection: "s1" }) }, slidesArt)
      const state = () => container.querySelector("[data-art-panel]")?.getAttribute("data-art-panel")
      fireEvent.click(await screen.findByRole("button", { name: "Change style" }))
      expect(state()).toBe("gallery")
      fireEvent.click(await screen.findByRole("button", { name: "Preview the lumina style" }))
      expect(state()).toBe("preview")
      fireEvent.keyDown(document, { key: "Escape" })
      expect(state()).toBe("gallery")
      fireEvent.keyDown(document, { key: "Escape" })
      expect(state()).toBe("result")
    })

    it("a style that arrives while the gallery is open unasked is shown", async () => {
      const { container, rerender } = mount({}, slidesArt)
      expect(container.querySelector("[data-art-panel]")?.getAttribute("data-art-panel")).toBe("gallery")
      rerender({ snapshot: snapshot({ artDirection: "s1" }) })
      expect(container.querySelector("[data-art-panel]")?.getAttribute("data-art-panel")).toBe("result")
      await waitFor(() => expect(frames()).toHaveLength(2))
    })
  })

  describe("without the ports to choose", () => {
    const withoutChoosing = (m: MemoryPorts) => {
      delete m.ports.chooseStyle
      delete m.ports.chooseTemplate
    }

    it("no style yet: no art direction yet; while the agent works, it is being made", () => {
      const idle = mount({}, withoutChoosing)
      expect(idle.container.textContent).toContain("No art direction yet")
      expect(calls(idle.m, "listStyles")).toEqual([])
      idle.unmount()
      mount({ busy: true }, withoutChoosing)
      expect(within(panel()).getByRole("status").textContent).toContain("Making the art direction…")
    })

    it("the template in use is named, and no template can be pressed", async () => {
      const { m } = mount({ snapshot: snapshot({ template: "templates/corporate.pptx" }) }, withoutChoosing)
      expect(screen.getByText("In use: corporate")).toBeTruthy()
      await act(async () => {})
      expect(calls(m, "listTemplates")).toEqual([])
      expect(screen.queryByRole("button", { name: /template/ })).toBeNull()
    })
  })

  describe("the templates", () => {
    it("the reader's come first, the one in use is marked, and a press hands its name to the chat", async () => {
      const { m, container } = mount({ snapshot: snapshot({ template: "templates/builtin-a.pptx", artDirection: "s1" }) }, (m) => {
        slidesArt(m)
        m.ports.listTemplates = async () => [
          { name: "builtin-a", description: "Builtin A", source: "builtin" },
          { name: "my-brand", description: "Company brand", source: "user" },
        ]
      })
      await screen.findByRole("button", { name: "Use the my-brand template" })
      const names = [...container.querySelectorAll("[data-templates] button")].map((button) => button.getAttribute("aria-label"))
      expect(names).toEqual(["Use the my-brand template", "Use the builtin-a template"])
      expect(screen.getByRole("button", { name: "Use the builtin-a template" }).hasAttribute("data-current")).toBe(true)
      expect(screen.getByText("In use: builtin-a")).toBeTruthy()
      fireEvent.click(screen.getByRole("button", { name: "Use the my-brand template" }))
      await waitFor(() => expect(calls(m, "chooseTemplate")).toEqual([["my-brand"]]))
    })
  })

  it("no deck yet: no art direction yet", () => {
    renderWithIntl(<ArtPanel snapshot={null} ports={null} busy={false} active />)
    expect(screen.getByText("No art direction yet")).toBeTruthy()
  })

  it("speaks Japanese", async () => {
    const m = make()
    renderWithIntl(<ArtPanel snapshot={snapshot({ artDirection: "s1" })} ports={{ ...m.ports, loadArtDirection: async (stamp) => ({ kind: "slides", stamp, parts: PARTS }) }} busy={false} active />, { locale: "ja" })
    await screen.findByText("サンプル 2 枚")
    expect(screen.getByRole("button", { name: "スタイルを変更" })).toBeTruthy()
  })
})
