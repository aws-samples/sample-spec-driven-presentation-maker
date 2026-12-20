// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * agentAnimation — the agents drawing the changed parts of a slide on the stage: a cursor with
 * the agent's name, the part's frame dragged open, the part landing, its words typed.
 *
 * It runs on a scene the stage has built (`SvgSlide`): the parts to draw start hidden
 * (`opacity: 0`) and the session shows them one after another. Which agent draws a part comes
 * from its compose class and its character count. The session owns every timer and frame it
 * starts; `cancel` puts every part in its final state at once.
 */

import type { SvgPart } from "@/deck-surface/ports"

const WIREFRAME_LEAD_MS = 400
const TYPE_DURATION_MS = 800
const MIN_CHAR_MS = 15
const MAX_CHAR_MS = 50
const SVG_NS = "http://www.w3.org/2000/svg"

const AGENTS = [
  { name: "Layout", token: "--agent-layout" },
  { name: "Content", token: "--agent-content" },
  { name: "Visual", token: "--agent-visual" },
  { name: "Data", token: "--agent-data" },
  { name: "Decorator", token: "--agent-decorator" },
] as const

export interface AgentAnimationScene {
  /** The box the SVG fills; the cursors and frames are drawn over it, in its parent. */
  container: HTMLElement
  svgEl: SVGSVGElement
  /** The viewBox: x, y, width, height. */
  vb: number[]
  /** Each part with the `<g data-index>` that holds it and its key (`partKey`). */
  parts: { part: SvgPart; index: number; key: string }[]
}

export interface AgentAnimationSession {
  /** Stops at once, every part in its final state. */
  cancel: () => void
}

type ResolvedAgent = { name: string; color: string; glow: string; bg: string }

function resolveAgents(): ResolvedAgent[] {
  const root = typeof document !== "undefined" ? document.documentElement : null
  return AGENTS.map((agent) => {
    const raw = root ? getComputedStyle(root).getPropertyValue(agent.token).trim() : ""
    const base = raw || "oklch(0.6 0 0)"
    return {
      name: agent.name,
      color: `color-mix(in oklab, ${base} 55%, transparent)`,
      glow: `color-mix(in oklab, ${base} 10%, transparent)`,
      bg: base,
    }
  })
}

function assignAgent(part: SvgPart, agents: ResolvedAgent[]) {
  const cls = part.cls || ""
  if (cls === "TitleText" || cls === "SubtitleText") return agents[0]
  if (part.chars > 20) return agents[1]
  if (cls === "Graphic" || cls.includes("image")) return agents[2]
  if (cls.includes("ConnectorShape") || cls.includes("line")) return agents[3]
  return agents[4]
}

/** The cursor: an arrow in the agent's colour and a label with its name. */
function cursorNode(agent: ResolvedAgent): HTMLDivElement {
  const cursor = document.createElement("div")
  cursor.className = "absolute"
  cursor.style.cssText = "left:0;top:0;opacity:0;z-index:20;will-change:transform,opacity;transition:transform 0.3s cubic-bezier(0.22, 1, 0.36, 1), opacity 0.3s ease-out;"
  const arrow = document.createElementNS(SVG_NS, "svg")
  for (const [name, value] of [["width", "14"], ["height", "14"], ["viewBox", "0 0 24 24"], ["fill", "none"]]) arrow.setAttribute(name, value)
  const path = document.createElementNS(SVG_NS, "path")
  path.setAttribute("d", "M5 3l14 8.5L12 14l-2.5 7L5 3z")
  path.setAttribute("fill", agent.bg)
  path.setAttribute("stroke", "color-mix(in oklab, var(--background) 60%, transparent)")
  path.setAttribute("stroke-width", "1.5")
  arrow.appendChild(path)
  const label = document.createElement("span")
  label.className = "absolute left-3 top-3 whitespace-nowrap rounded px-[7px] py-0.5 text-[11px] font-semibold text-background shadow-[var(--shadow-float)]"
  label.style.background = agent.bg
  label.textContent = agent.name
  cursor.append(arrow, label)
  return cursor
}

/** One typewriter frame loop for every part being typed. */
interface Typewriter { spans: { el: Element; fullText: string }[]; charMs: number; startedAt: number; total: number; shown: number }
const typewriters = new Set<Typewriter>()
let frameId: number | null = null

function show(writer: Typewriter, count: number) {
  let remaining = count
  for (const span of writer.spans) {
    const length = Math.min(span.fullText.length, Math.max(0, remaining))
    if (span.el.textContent?.length !== length) span.el.textContent = span.fullText.slice(0, length)
    remaining -= span.fullText.length
  }
}

function tick(now: number) {
  frameId = null
  for (const writer of typewriters) {
    const target = Math.min(writer.total, Math.max(0, Math.floor((now - writer.startedAt) / writer.charMs)))
    // A stalled frame catches up 2 characters at a time, so a word never lands at once.
    const shown = target - writer.shown > 4 ? writer.shown + 2 : target
    if (shown !== writer.shown) {
      writer.shown = shown
      show(writer, shown)
    }
    if (shown >= writer.total) typewriters.delete(writer)
  }
  if (typewriters.size > 0) frameId = requestAnimationFrame(tick)
}

/** Types a part's words; the returned function shows them all at once. */
function typewrite(group: SVGGElement): () => void {
  const spans: { el: Element; fullText: string }[] = []
  group.querySelectorAll("tspan").forEach((span) => {
    if (span.querySelectorAll("tspan").length === 0 && span.textContent) {
      // textLength / lengthAdjust go for good: put back after typing, webkit squeezes the glyphs.
      for (const attribute of ["textLength", "lengthAdjust"]) span.removeAttribute(attribute)
      spans.push({ el: span, fullText: span.textContent })
      span.textContent = ""
    }
  })
  if (!spans.length) return () => {}
  const total = spans.reduce((sum, span) => sum + span.fullText.length, 0)
  const charMs = Math.max(MIN_CHAR_MS, Math.min(MAX_CHAR_MS, Math.floor(TYPE_DURATION_MS / total)))
  const writer: Typewriter = { spans, charMs, startedAt: performance.now(), total, shown: 0 }
  typewriters.add(writer)
  if (frameId === null) frameId = requestAnimationFrame(tick)
  return () => {
    typewriters.delete(writer)
    show(writer, writer.total)
  }
}

/**
 * Draws the parts named in `targets` (their keys) on a built scene, `stagger` ms apart, and
 * calls `onComplete` when the last has landed.
 */
export function startAgentAnimation(
  scene: AgentAnimationScene,
  targets: Set<string>,
  stagger: number,
  onComplete: () => void,
): AgentAnimationSession {
  const { container, svgEl, vb, parts } = scene
  const agents = resolveAgents()
  const timers = new Set<ReturnType<typeof setTimeout>>()
  const typing = new Set<() => void>()
  const overlay = document.createElement("div")
  let cancelled = false

  overlay.className = "absolute inset-0 pointer-events-none"
  // Marks a drawing in progress; the docs' key-visual recorder (docs/assets/src/hero/record.cjs) waits on it.
  overlay.dataset.agentDrawing = ""
  container.parentElement?.appendChild(overlay)

  const schedule = (callback: () => void, delay: number) => {
    const timer = setTimeout(() => {
      timers.delete(timer)
      if (!cancelled) callback()
    }, delay)
    timers.add(timer)
  }

  // Cursors move by transform (the compositor), not left/top: typing relayouts the SVG every
  // few frames, and a left/top transition would stutter with it. The box does not change mid-run.
  const box = container.getBoundingClientRect()
  const moveCursor = (cursor: HTMLDivElement, leftPct: number, topPct: number) => {
    cursor.style.transform = `translate3d(${(leftPct / 100) * box.width}px, ${(topPct / 100) * box.height}px, 0)`
  }
  const groupOf = (index: number) => svgEl.querySelector(`g[data-index="${index}"]`) as SVGGElement | null

  let order = 0
  parts.forEach(({ part, index, key }) => {
    if (!targets.has(key) || !part.bbox) return
    const at = order++
    const agent = assignAgent(part, agents)
    const { bbox } = part
    const left = (bbox.x / vb[2]) * 100
    const top = (bbox.y / vb[3]) * 100
    const width = (bbox.w / vb[2]) * 100
    const height = (bbox.h / vb[3]) * 100

    schedule(() => {
      const cursor = cursorNode(agent)
      moveCursor(cursor, left, Math.max(0, top - 5))
      overlay.appendChild(cursor)
      requestAnimationFrame(() => {
        if (cancelled) return
        cursor.style.opacity = "1"
        moveCursor(cursor, left, top)
      })

      schedule(() => {
        const wireframe = document.createElement("div")
        wireframe.className = "absolute"
        wireframe.style.cssText = `left:${left}%;top:${top}%;width:${width}%;height:${height}%;border:1px solid ${agent.color};border-radius:2px;box-shadow:inset 0 0 16px ${agent.glow};opacity:1;clip-path:inset(0 100% 100% 0);animation:asp-wf-drag 0.35s cubic-bezier(0.16,1,0.3,1) forwards;`
        overlay.appendChild(wireframe)
        moveCursor(cursor, ((bbox.x + bbox.w) / vb[2]) * 100, ((bbox.y + bbox.h) / vb[3]) * 100)

        schedule(() => {
          const group = groupOf(index)
          if (group) {
            group.style.opacity = "1"
            // Landing: the part lights up, then settles. One part at a time keeps the filter's cost bounded.
            group.style.filter = "brightness(2) saturate(0.5)"
            group.style.transition = "filter 0.5s cubic-bezier(0.16,1,0.3,1)"
            requestAnimationFrame(() => {
              if (!cancelled) group.style.filter = "brightness(1) saturate(1)"
            })
            typing.add(typewrite(group))
          }
          schedule(() => {
            wireframe.style.transition = "opacity 0.4s ease-out"
            wireframe.style.opacity = "0"
            cursor.style.transition = "opacity 0.4s ease-out"
            cursor.style.opacity = "0"
          }, 500)
        }, WIREFRAME_LEAD_MS - 50)
      }, 250)
    }, at * stagger)
  })

  schedule(() => {
    overlay.remove()
    onComplete()
  }, order * stagger + WIREFRAME_LEAD_MS + 1000)

  return {
    cancel: () => {
      if (cancelled) return
      cancelled = true
      timers.forEach(clearTimeout)
      timers.clear()
      typing.forEach((finish) => finish())
      typing.clear()
      for (const { index, key } of parts) {
        const group = targets.has(key) ? groupOf(index) : null
        if (group) {
          group.style.opacity = "1"
          group.style.filter = ""
        }
      }
      overlay.remove()
    },
  }
}
