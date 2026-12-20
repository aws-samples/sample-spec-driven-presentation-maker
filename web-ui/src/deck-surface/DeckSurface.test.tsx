// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * The surface's root, with both sets of ports (design §10.1): the four states of the reading,
 * what each port adds, the tab and its automatic switch held back while editing, the reset,
 * a slide asked for from outside, a panel that fails, collapsing, and the notices.
 */

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { act, fireEvent, screen, waitFor, within } from "@testing-library/react"
import { createRef, type ComponentProps } from "react"
import { renderWithIntl } from "@/test/renderWithIntl"
import { deckSnapshot } from "@/test/deckSnapshot"
import { PORT_SETS, type MemoryPorts } from "@/deck-surface/testing/memoryPorts"
import { saveDrafts } from "@/deck-surface/comments/drafts"
import type { DeckPorts, DeckRead, DeckSnapshot, DeckSurfaceHandle, SurfaceState } from "@/deck-surface/ports"

const brief = vi.hoisted(() => ({ fail: false }))
vi.mock("@/deck-surface/brief/BriefPanel", async (orig) => {
  const real = await orig<typeof import("@/deck-surface/brief/BriefPanel")>()
  return {
    ...real,
    BriefPanel: (props: ComponentProps<typeof real.BriefPanel>) => {
      if (brief.fail) throw new Error("the brief cannot be drawn")
      return <real.BriefPanel {...props} />
    },
  }
})

import { DeckSurface } from "./DeckSurface"

const OUTLINE = ["# Deck", "", "## Opening", "", "- [one] First claim", "", "- [two] Second claim", ""].join("\n")
const STAMPS = { one: "1", two: "1" }
const deck = (change: Partial<DeckSnapshot> = {}, stamps: Record<string, string | null> = STAMPS) =>
  deckSnapshot(stamps, { brief: "# Brief\n\nWhat the deck is for.\n", outline: OUTLINE, ...change })
const ready = (d: DeckSnapshot = deck()): DeckRead => ({ status: "ready", deck: d })

type Props = Partial<ComponentProps<typeof DeckSurface>>

const tabs = () => screen.getAllByRole("tab")
const tab = (name: string) => tabs().find((element) => element.dataset.tab === name)!
const selectedTab = () => tabs().find((element) => element.getAttribute("aria-selected") === "true")?.dataset.tab ?? null
const visiblePanel = () => [...document.querySelectorAll<HTMLElement>("[data-surface='panel']")].filter((p) => !p.hidden).map((p) => p.dataset.tab)
const firstRow = () => document.querySelector<HTMLElement>("[data-surface='outline-row'][data-slug='one']")!
const root = () => document.querySelector<HTMLElement>("[data-surface='root']")!

function editFirstClaim(text = "Edited claim") {
  fireEvent.doubleClick(firstRow().querySelector("[data-row-button]")!)
  const field = firstRow().querySelector<HTMLTextAreaElement>("textarea[name='outline-claim']")!
  fireEvent.change(field, { target: { value: text } })
  fireEvent.keyDown(field, { key: "Enter" })
}

afterEach(() => { brief.fail = false })

describe.each(PORT_SETS)("DeckSurface ($name ports)", ({ name, make }) => {
  let m: MemoryPorts
  beforeEach(() => {
    localStorage.clear()
    m = make()
    for (const slug of Object.keys(STAMPS)) m.slides.set(slug, { kind: "image", stamp: "1", src: `https://x/${slug}.png` })
  })

  function mount(props: Props = {}) {
    const base = (): ComponentProps<typeof DeckSurface> => ({ read: ready(), ports: m.ports, placement: { height: "fill" }, agent: m.agent })
    const view = renderWithIntl(<DeckSurface {...base()} {...props} />)
    return { ...view, rerender: (next: Props) => view.rerender(<DeckSurface {...base()} {...props} {...next} />) }
  }

  describe("the reading's four states", () => {
    it("loading: the tabs are drawn but cannot be pressed, and no panel is shown", () => {
      mount({ read: { status: "loading" } })
      expect(root().dataset.state).toBe("loading")
      expect(tabs()).toHaveLength(4)
      expect(tabs().every((t) => t.getAttribute("aria-disabled") === "true")).toBe(true)
      expect(selectedTab()).toBeNull()
      expect(visiblePanel()).toEqual([])
      expect(screen.getByText("Loading the deck…")).toBeTruthy()
      fireEvent.click(tab("outline"))
      expect(selectedTab()).toBeNull()
    })

    it("failed: the reason, and Reload reads again", () => {
      const retry = vi.fn()
      mount({ read: { status: "failed", message: "HTTP 404", retry } })
      expect(screen.getByText("Couldn't load the deck")).toBeTruthy()
      expect(screen.getByText("HTTP 404")).toBeTruthy()
      fireEvent.click(screen.getByRole("button", { name: "Reload" }))
      expect(retry).toHaveBeenCalledTimes(1)
      expect(visiblePanel()).toEqual([])
    })

    it("empty: four tabs to press, each saying there is nothing yet, no operations", () => {
      mount({ read: { status: "empty" } })
      expect(selectedTab()).toBe("brief")
      expect(screen.getByText("No brief yet")).toBeTruthy()
      fireEvent.click(tab("outline"))
      expect(screen.getByText("No outline yet")).toBeTruthy()
      fireEvent.click(tab("slides"))
      expect(screen.getByText("No slides yet")).toBeTruthy()
      fireEvent.click(tab("artDirection"))
      expect(screen.getByText("No art direction yet")).toBeTruthy()
      expect(m.calls.filter((call) => call.port === "listStyles")).toEqual([])
      expect(screen.queryByRole("button", { name: "Open folder" })).toBeNull()
      expect(screen.queryByRole("heading", { level: 2 })).toBeNull()
    })

    it("empty while the agent works: each tab says it is being made", () => {
      mount({ read: { status: "empty" }, agent: { busy: true, phase: null } })
      expect(screen.getByText("Drafting the brief…")).toBeTruthy()
      fireEvent.click(tab("outline"))
      expect(screen.getByText("Structuring the outline…")).toBeTruthy()
      fireEvent.click(tab("slides"))
      expect(screen.getByText("Composing slides…")).toBeTruthy()
    })

    it("ready: the title, and a deck with slides opens on the Slides tab with its stage", async () => {
      mount()
      expect(root().dataset.state).toBe("ready")
      expect(screen.getByRole("heading", { level: 2, name: "Deck" }).className).toContain("text-sm")
      expect(selectedTab()).toBe("slides")
      expect(visiblePanel()).toEqual(["slides"])
      await waitFor(() => expect(document.querySelector("[data-surface='stage'] img")).toBeTruthy())
      expect(document.querySelectorAll("[data-surface='thumb']")).toHaveLength(2)
    })

    it("ready without a slide to show: Brief first, and the deck's operations on every tab", () => {
      mount({ read: ready(deck({}, { one: null })) })
      expect(selectedTab()).toBe("brief")
      expect(screen.getByRole("button", { name: "Open folder" })).toBeTruthy()
      fireEvent.click(tab("outline"))
      expect(screen.getByRole("button", { name: "Open folder" })).toBeTruthy()
    })
  })

  describe("what the ports add", () => {
    it("no comment tool without submitComments; a read-only outline without saveOutline", () => {
      mount({ ports: { ...m.ports, submitComments: undefined, saveOutline: undefined } })
      expect(screen.queryByTitle("Comment on the slides (C)")).toBeNull()
      fireEvent.click(tab("outline"))
      expect(firstRow()).toBeTruthy()
      expect(screen.queryByRole("button", { name: /Send changes/ })).toBeNull()
    })

    it("the comment tool and the outline's send with them", () => {
      mount()
      expect(screen.getByTitle("Comment on the slides (C)")).toBeTruthy()
      fireEvent.click(tab("outline"))
      editFirstClaim()
      expect(screen.getByRole("button", { name: /Send changes/ })).toBeTruthy()
    })

    it("swapped for a set without saveOutline, tellChat and submitComments and back, keeps the outline's edit and the comments", () => {
      if (m.ports.storage) saveDrafts(m.ports.storage, "d1", { seq: 1, frames: [{ name: "A", slide: "one", rect: [0, 0, 10, 10], text: "bigger" }] })
      const view = mount()
      fireEvent.click(tab("outline"))
      editFirstClaim()
      const bare: DeckPorts = { ...m.ports, saveOutline: undefined, tellChat: undefined, submitComments: undefined, storage: undefined }
      view.rerender({ ports: bare })
      expect(screen.queryByRole("button", { name: /Send changes/ })).toBeNull()
      view.rerender({ ports: m.ports })
      expect(firstRow().querySelector("[data-row-button]")!.textContent).toContain("Edited claim")
      expect(screen.getByText("2 unsent changed lines")).toBeTruthy()
      if (m.ports.storage) {
        fireEvent.click(tab("slides"))
        expect(document.querySelector("[data-review-tray]")?.textContent).toContain("1 comment")
      }
    })
  })

  describe("the tab", () => {
    it("an unsent outline edit outlives a change of tab and of phase; the tab held back gets a dot, and opening it clears it", () => {
      const states: SurfaceState[] = []
      const view = mount({ agent: { busy: false, phase: "outline" }, onState: (s) => states.push(s) })
      fireEvent.click(tab("outline"))
      editFirstClaim()
      expect(states.at(-1)?.outlineDirty).toBe(true)
      fireEvent.click(tab("brief"))
      fireEvent.click(tab("outline"))
      expect(firstRow().querySelector("[data-row-button]")!.textContent).toContain("Edited claim")
      // The agent starts composing: the tab stays, Slides gets a dot.
      view.rerender({ agent: { busy: true, phase: "slides" } })
      expect(selectedTab()).toBe("outline")
      expect(tab("slides").querySelector("[data-mark='held']")).toBeTruthy()
      expect(tab("slides").getAttribute("aria-label")).toContain("changed while you were editing")
      expect(screen.getByText("2 unsent changed lines")).toBeTruthy()
      fireEvent.click(tab("slides"))
      expect(tab("slides").querySelector("[data-mark='held']")).toBeNull()
      fireEvent.click(tab("outline"))
      expect(screen.getByText("2 unsent changed lines")).toBeTruthy()
    })

    it("switches on its own while the reader is not editing", () => {
      const view = mount({ read: ready(deck({ outline: null }, { one: null })), agent: { busy: true, phase: "brief" } })
      expect(selectedTab()).toBe("brief")
      view.rerender({ read: ready(deck({}, { one: null })), agent: { busy: true, phase: "brief" } })
      expect(selectedTab()).toBe("outline")
      view.rerender({ read: ready(deck({}, { one: "1" })), agent: { busy: true, phase: "brief" } })
      expect(selectedTab()).toBe("slides")
    })

    it("tells the page what is shown; on ready → loading it is back at its start, the outline not dirty", () => {
      const states: SurfaceState[] = []
      const view = mount({ onState: (s) => states.push(s) })
      expect(states.at(-1)).toEqual({ tab: "slides", slide: "one", unsentComments: 0, outlineDirty: false, dragging: false })
      fireEvent.click(tab("outline"))
      editFirstClaim()
      expect(states.at(-1)?.outlineDirty).toBe(true)
      const before = states.length
      view.rerender({ read: { status: "loading" } })
      expect(states.slice(before)).toEqual([{ tab: null, slide: null, unsentComments: 0, outlineDirty: false, dragging: false }])
    })

    // The tray opens on a comment there is; drafts are put in through the storage, which the view's set has not.
    it.runIf(name === "webui")("showComments brings the Slides tab and opens the tray", () => {
      saveDrafts(m.ports.storage!, "d1", { seq: 1, frames: [{ name: "A", slide: "one", rect: [0, 0, 10, 10], text: "bigger" }] })
      const handle = createRef<DeckSurfaceHandle>()
      mount({ ref: handle })
      expect(document.querySelector<HTMLElement>("[data-review-tray]")?.dataset.open).toBe("false")
      fireEvent.click(tab("brief"))
      act(() => handle.current!.showComments())
      expect(selectedTab()).toBe("slides")
      expect(document.querySelector<HTMLElement>("[data-review-tray]")?.dataset.open).toBe("true")
    })
  })

  describe("a slide asked for from outside", () => {
    it("waits for the deck; on the first ready it beats initialTab; onRevealed once", async () => {
      const onRevealed = vi.fn()
      const view = mount({ read: { status: "loading" }, initialTab: "outline", reveal: { slug: "two", seq: 1 }, onRevealed })
      expect(selectedTab()).toBe("outline")
      expect(onRevealed).not.toHaveBeenCalled()
      view.rerender({ read: ready() })
      expect(selectedTab()).toBe("slides")
      expect(screen.getByText("2 / 2")).toBeTruthy()
      expect(onRevealed).toHaveBeenCalledTimes(1)
      expect(onRevealed).toHaveBeenCalledWith(1)
      view.rerender({ read: ready(deck({ title: "Again" })) })
      expect(onRevealed).toHaveBeenCalledTimes(1)
    })

    it("a slug the deck does not have is dropped, and onRevealed is still called", () => {
      const onRevealed = vi.fn()
      const view = mount({ onRevealed })
      fireEvent.click(tab("brief"))
      view.rerender({ reveal: { slug: "gone", seq: 3 } })
      expect(selectedTab()).toBe("brief")
      expect(onRevealed).toHaveBeenCalledWith(3)
    })
  })

  it("a panel that throws leaves the header and the outer part's controls, and Reload draws it again and reads again", () => {
    vi.spyOn(console, "error").mockImplementation(() => {})
    const retry = vi.fn()
    brief.fail = true
    mount({ read: { status: "ready", deck: deck({}, { one: null }), problem: { kind: "stale", message: "", retry } }, headerSlot: <button>Favorite</button> })
    expect(screen.getByText("Something went wrong while showing this")).toBeTruthy()
    expect(tabs()).toHaveLength(4)
    expect(screen.getByRole("button", { name: "Favorite" })).toBeTruthy()
    brief.fail = false
    // The boundary's Reload (the reading's trouble has its own in a notice).
    fireEvent.click(screen.getAllByRole("button", { name: "Reload" }).find((button) => !button.closest("[data-surface='notice']"))!)
    expect(retry).toHaveBeenCalledTimes(1)
    expect(screen.queryByText("Something went wrong while showing this")).toBeNull()
    expect(document.querySelector("[data-surface='doc']")?.textContent).toContain("What the deck is for.")
  })

  it("a panel's fault clears when another deck is shown, without Reload", () => {
    vi.spyOn(console, "error").mockImplementation(() => {})
    brief.fail = true
    const view = mount({ read: ready(deck({ deckId: "first" }, { one: null })) })
    expect(screen.getByText("Something went wrong while showing this")).toBeTruthy()
    brief.fail = false
    view.rerender({ read: ready(deck({ deckId: "first", title: "Again" }, { one: null })) })
    expect(screen.getByText("Something went wrong while showing this")).toBeTruthy()
    view.rerender({ read: ready(deck({ deckId: "second" }, { one: null })) })
    expect(screen.queryByText("Something went wrong while showing this")).toBeNull()
    expect(document.querySelector("[data-surface='doc']")?.textContent).toContain("What the deck is for.")
  })

  it("collapsed: the header alone in sight, the panels kept in a hidden cell; a tab pressed asks to expand and is chosen", () => {
    const onExpandRequest = vi.fn()
    mount({ placement: { height: "content", wide: true, collapsed: true }, onExpandRequest, headerSlot: <button>Fold</button> })
    expect(root().dataset.collapsed).toBe("true")
    const slides = document.querySelector<HTMLElement>("[data-surface='panel'][data-tab='slides']")!
    expect(slides.querySelector("[data-surface='stage']")).not.toBeNull()
    expect(slides.closest("[hidden]")).not.toBeNull()
    expect(screen.getByRole("button", { name: "Fold" })).toBeTruthy()
    fireEvent.click(tab("outline"))
    expect(onExpandRequest).toHaveBeenCalledTimes(1)
    expect(selectedTab()).toBe("outline")
  })

  describe("a deck whose slides are not built yet", () => {
    it("shows the first slide's stage saying it is not built, and a thumbnail per slide", () => {
      const unbuilt = ["one", "two"].map((slug) => ({ slug, built: false, stamp: null }))
      mount({ read: ready(deck({ slides: unbuilt })) })
      const stage = document.querySelector<HTMLElement>("[data-surface='stage']")!
      expect(stage.textContent).toContain("Not built yet")
      expect(stage.className).toContain("border-border")
      expect(document.querySelectorAll("[data-surface='thumb']")).toHaveLength(2)
      expect(screen.queryByText("No slides yet")).toBeNull()
    })

    it("a deck without slides still says there are none", () => {
      mount({ read: ready(deck({ slides: [] }, {})), initialTab: "slides" })
      expect(document.querySelector("[data-surface='stage']")).toBeNull()
      expect(screen.getByText("No slides yet")).toBeTruthy()
    })
  })

  describe("inline (content): one cell for the four panels", () => {
    const panelOf = (name: string) => document.querySelector<HTMLElement>(`[data-surface='panel'][data-tab='${name}']`)!
    const showAll = () => screen.queryByRole("button", { name: "Show all" })
    // The cell's first child that is no panel: the box that holds the height.
    const keeper = () => [...(panelOf("slides").parentElement?.children ?? [])].find((el) => el.getAttribute("aria-hidden") === "true" && !el.hasAttribute("data-surface")) ?? null

    it("the Slides panel keeps its place under another tab: hidden from sight, not from the layout", () => {
      mount({ placement: { height: "content", wide: false }, initialTab: "brief" })
      expect(root().dataset.placement).toBe("content")
      const slides = panelOf("slides")
      expect(slides.hidden).toBe(false)
      expect(slides.className).toContain("invisible")
      expect(slides.getAttribute("aria-hidden")).toBe("true")
      expect(slides.querySelector("[data-surface='stage']")).not.toBeNull()
      expect(panelOf("brief").className).toContain("absolute")
      fireEvent.click(tab("slides"))
      expect(panelOf("slides").className).not.toContain("invisible")
      expect(panelOf("slides").hasAttribute("aria-hidden")).toBe(false)
    })

    it("the brief's band offers Show all only inline; shown whole, the brief is as tall as it is", () => {
      const view = mount({ placement: { height: "fill" }, initialTab: "brief" })
      expect(showAll()).toBeNull()
      view.unmount()
      mount({ placement: { height: "content", wide: false }, initialTab: "brief" })
      fireEvent.click(showAll()!)
      expect(panelOf("brief").className).not.toContain("absolute")
      const fit = screen.getByRole("button", { name: "Fit the height" })
      expect(fit.getAttribute("aria-expanded")).toBe("true")
      fireEvent.click(fit)
      expect(panelOf("brief").className).toContain("absolute")
    })

    it("full screen and back keep the stage: the same node, not drawn again", () => {
      const view = mount({ placement: { height: "content", wide: false } })
      const stage = document.querySelector("[data-surface='stage']")
      expect(stage).not.toBeNull()
      view.rerender({ placement: { height: "fill" } })
      expect(document.querySelector("[data-surface='stage']")).toBe(stage)
      view.rerender({ placement: { height: "content", wide: false } })
      expect(document.querySelector("[data-surface='stage']")).toBe(stage)
    })

    it("before the deck, a box of a slide's shape holds the height; no slides yet, the same", () => {
      const view = mount({ placement: { height: "content", wide: false }, read: { status: "loading" } })
      expect(keeper()).not.toBeNull()
      view.rerender({ read: ready(deck({ slides: [] }, {})) })
      expect(panelOf("slides").className).toContain("absolute")
      expect(keeper()).not.toBeNull()
    })
  })

  it("trouble reading the deck again is an error notice with its retry; the deck stays, and the notice goes with the trouble", () => {
    const retry = vi.fn()
    const view = mount()
    const stage = document.querySelector("[data-surface='stage']")
    const notices = () => document.querySelectorAll<HTMLElement>("[data-surface='notice'][data-surface-notice='error']")
    view.rerender({ read: { status: "ready", deck: deck(), problem: { kind: "stale", message: "m", retry } } })
    expect(notices()).toHaveLength(1)
    expect(notices()[0].textContent).toContain("m")
    expect(document.querySelector("[data-surface='stage']")).toBe(stage)
    fireEvent.click(within(notices()[0]).getByRole("button", { name: "Reload" }))
    expect(retry).toHaveBeenCalledTimes(1)
    view.rerender({ read: { status: "ready", deck: deck(), problem: { kind: "stopped", message: "gone", retry } } })
    expect(notices()).toHaveLength(1)
    expect(within(notices()[0]).getByRole("button", { name: "Resume following" })).toBeTruthy()
    view.rerender({ read: ready() })
    expect(notices()).toHaveLength(0)
  })

  it("the notice's live regions are there before any notice and read its words", async () => {
    mount({ ports: { ...m.ports, saveOutline: async () => { throw new Error("disk full") } } })
    const live = document.querySelector<HTMLElement>("[data-surface-live]")!
    const alert = within(live).getByRole("alert")
    expect(alert.textContent).toBe("")
    fireEvent.click(tab("outline"))
    editFirstClaim()
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: /Send changes/ })) })
    expect(alert.textContent).toContain("disk full")
  })
})

describe("DeckSurface — a deleted comment", () => {
  it("its Undo is a button in the surface, and it puts the comment back", () => {
    localStorage.clear()
    const m = PORT_SETS[0].make()
    saveDrafts(m.ports.storage!, "d1", { seq: 1, frames: [{ name: "A", slide: "one", rect: [10, 10, 200, 100], text: "bigger" }] })
    renderWithIntl(<div data-testid="page" className="h-full"><DeckSurface read={ready()} ports={m.ports} placement={{ height: "fill" }} agent={m.agent} /></div>)
    fireEvent.click(screen.getByRole("button", { name: "Show frames" }))
    const rows = () => [...document.querySelectorAll("[data-review-tray-row]")].map((row) => row.getAttribute("data-review-tray-row"))
    fireEvent.click(document.querySelector<HTMLElement>('[data-review-tray-row="A"]')!.querySelector("button")!)
    const notice = document.querySelector<HTMLElement>("[data-surface='notice']")!
    expect(notice.textContent).toContain("Deleted comment A")
    // The last thing in the surface's root: it lies on the root's bottom edge.
    expect(root().lastElementChild).toBe(notice.closest(".surface-notice-anchor"))
    expect(rows()).toEqual([])
    fireEvent.click(tab("brief"))
    fireEvent.click(within(notice).getByRole("button", { name: "Undo" }))
    fireEvent.click(tab("slides"))
    expect(rows()).toEqual(["A"])
  })
})

describe("DeckSurface — an HTML deck on the Slides tab, and the comment tool", () => {
  const HTML = { playerSrc: "https://bucket.s3.amazonaws.com/html/d1/abc.html?X-Amz-Signature=x", build: "https://bucket.s3.amazonaws.com/html/d1/abc.html" }
  const HTML_STAMPS = { s1: "1", s2: "1", s3: "1" }
  const htmlDeck = (change: Partial<DeckSnapshot> = {}) => deckSnapshot(HTML_STAMPS, { format: "html", htmlDeck: HTML, ...change })
  const player = () => document.querySelector<HTMLIFrameElement>('iframe[title="HTML deck: Deck"]')
  const toolButton = () => screen.getByTitle("Comment on the slides (C)")
  const layers = () => document.querySelectorAll("[data-review-layer]")

  function htmlPorts(): DeckPorts {
    const m = PORT_SETS[0].make()
    for (const slug of Object.keys(HTML_STAMPS)) m.slides.set(slug, { kind: "frame", stamp: "1", src: `https://bucket.s3.amazonaws.com/d1/${slug}.html` })
    return m.ports
  }
  function mount(d: DeckSnapshot = htmlDeck(), p: DeckPorts = htmlPorts(), props: Props = {}) {
    const view = renderWithIntl(<DeckSurface read={ready(d)} ports={p} placement={{ height: "fill" }} agent={{ busy: false, phase: "slides" }} {...props} />)
    return { ...view, rerender: (next: DeckSnapshot) => view.rerender(<DeckSurface read={ready(next)} ports={p} placement={{ height: "fill" }} agent={{ busy: false, phase: "slides" }} {...props} />) }
  }
  beforeEach(() => { localStorage.clear() })

  it("one slide and a thumbnail per slide; a thumbnail moves the player to that slide (reveal.js index n-1)", () => {
    mount()
    expect(screen.getByText("1 / 3")).toBeTruthy()
    expect(screen.getAllByRole("button", { name: /^Slide \d: / })).toHaveLength(3)
    expect(player()!.getAttribute("src")).toBe(HTML.playerSrc)
    fireEvent.click(screen.getByRole("button", { name: "Slide 3: s3" }))
    expect(player()!.getAttribute("src")).toBe(`${HTML.playerSrc}#/2`)
  })

  it("← → move between slides", () => {
    mount()
    fireEvent.keyDown(document.body, { key: "ArrowRight" })
    expect(screen.getByText("2 / 3")).toBeTruthy()
    fireEvent.keyDown(document.body, { key: "ArrowLeft" })
    expect(screen.getByText("1 / 3")).toBeTruthy()
  })

  it("marks slide scripts that reach outside the deck in the header, beside the HTML badge; nothing without warnings", () => {
    const view = mount(htmlDeck({ scriptWarnings: [{ slug: "s2", kinds: ["external-url"] }] }))
    const mark = screen.getByRole("img", { name: /Slide scripts on s2 can send data outside the deck \(external URLs\)/ })
    expect(mark.className).toContain("text-warning-text")
    expect(screen.getByText("HTML")).toBeTruthy()
    expect(screen.getByRole("button", { name: "Present in a new tab" })).toBeTruthy()
    view.rerender(htmlDeck())
    expect(screen.queryByRole("img", { name: /Slide scripts/ })).toBeNull()
  })

  it("counts the comments not sent (on slides the deck has) and a comment chosen in the tray brings its slide", () => {
    const p = htmlPorts()
    saveDrafts(p.storage!, "d1", { seq: 2, frames: [{ name: "A", slide: "s3", rect: [0, 0, 10, 10], text: "bigger" }, { name: "B", slide: "gone", rect: [0, 0, 10, 10], text: "" }] })
    const states: SurfaceState[] = []
    mount(deckSnapshot(HTML_STAMPS), p, { onState: (s) => states.push(s) })
    expect(states.at(-1)?.unsentComments).toBe(1)
    expect(screen.getByText("1 / 3")).toBeTruthy()
    fireEvent.click(screen.getByRole("button", { name: "Show frames" }))
    fireEvent.click(screen.getByRole("button", { name: "Comment A" }))
    expect(screen.getByText("3 / 3")).toBeTruthy()
  })

  it("C toggles the tool; the HTML deck shows the stage slide's still preview instead of the player while it is on", async () => {
    mount()
    expect(toolButton().getAttribute("aria-pressed")).toBe("false")
    expect(layers()).toHaveLength(0)
    fireEvent.keyDown(window, { key: "c" })
    expect(toolButton().getAttribute("aria-pressed")).toBe("true")
    expect(player()).toBeNull()
    expect(layers()).toHaveLength(1)
    await waitFor(() => expect(document.querySelector('iframe[sandbox=""]')?.getAttribute("src")).toBe("https://bucket.s3.amazonaws.com/d1/s1.html"))
    fireEvent.keyDown(window, { key: "Escape" })
    expect(player()).not.toBeNull()
  })

  it("C follows the surface's keys: not with the focus outside the surface, yes on the body, nothing while collapsed", () => {
    const outside = document.createElement("button")
    document.body.appendChild(outside)
    try {
      const view = mount()
      outside.focus()
      fireEvent.keyDown(outside, { key: "c" })
      expect(toolButton().getAttribute("aria-pressed")).toBe("false")
      outside.blur()
      fireEvent.keyDown(document.body, { key: "c" })
      expect(toolButton().getAttribute("aria-pressed")).toBe("true")
      fireEvent.keyDown(document.body, { key: "c" })
      expect(toolButton().getAttribute("aria-pressed")).toBe("false")
      view.unmount()
      mount(htmlDeck(), htmlPorts(), { placement: { height: "content", wide: true, collapsed: true } })
      fireEvent.keyDown(document.body, { key: "c" })
      expect(toolButton().getAttribute("aria-pressed")).toBe("false")
    } finally {
      outside.remove()
    }
  })

  it("with the tool on, its hint lies over the slide, inside the stage, so the stage keeps its size", () => {
    mount()
    fireEvent.keyDown(window, { key: "c" })
    const hint = screen.getAllByRole("status").find((element) => element.textContent?.includes("Drag to outline"))!
    expect(hint.closest("[data-surface='stage']")).not.toBeNull()
    expect(hint.parentElement!.className).toContain("absolute")
  })

  it("the slide's hover button turns the tool on; over the player, the box around it marks the hover", () => {
    mount()
    const cta = screen.getByTitle("Comment on this slide (C)")
    const slide = player()!.closest(".group\\/slide")!
    const zone = slide.parentElement!
    fireEvent.mouseEnter(zone)
    expect(slide.hasAttribute("data-hover")).toBe(true)
    fireEvent.mouseLeave(zone)
    expect(slide.hasAttribute("data-hover")).toBe(false)
    fireEvent.click(cta)
    expect(toolButton().getAttribute("aria-pressed")).toBe("true")
    expect(screen.queryAllByTitle("Comment on this slide (C)")).toHaveLength(0)
  })

  it("no tool and no tray without the ports to send comments, and C does nothing", () => {
    mount(htmlDeck(), { ...htmlPorts(), submitComments: undefined, tellChat: undefined })
    expect(screen.queryByTitle("Comment on the slides (C)")).toBeNull()
    expect(document.querySelector("[data-review-tray]")).toBeNull()
    fireEvent.keyDown(window, { key: "c" })
    expect(layers()).toHaveLength(0)
  })

  it("the Brief tab lists the brief's headings; the Art direction tab is the gallery, and the root says it is compact", () => {
    const { container } = mount(htmlDeck({ brief: "# Brief\n\n## Audience\n\ntext\n\n## Goal\n\nmore\n" }))
    fireEvent.click(tab("brief"))
    expect(screen.getByRole("navigation", { name: "In this brief" })).toBeTruthy()
    expect(screen.getByText("specs/brief.md")).toBeTruthy()
    expect(root().getAttribute("data-layout")).toBe("compact")
    expect(container.querySelector("[data-art-panel]")?.hasAttribute("hidden")).toBe(true)
    fireEvent.click(tab("artDirection"))
    expect(container.querySelector("[data-art-panel]")?.getAttribute("data-art-panel")).toBe("gallery")
  })
})
