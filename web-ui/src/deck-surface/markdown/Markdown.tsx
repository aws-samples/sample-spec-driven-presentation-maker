// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * Markdown — a document of the deck (the brief, an art direction of the older form) drawn from
 * marked's tokens (tokens.ts) as React elements. No HTML string reaches the DOM: raw HTML in
 * the document is shown as its text, and a link opens only through `openLink` and only for
 * `http:`, `https:` and `mailto:`. Without `openLink` a link is its label with its address
 * beside it, as text.
 *
 * What a brief is written with is drawn as what it means:
 *
 * - `[MUST]`, `[MUST NOT]`, `[PREFER]` are chips;
 * - a HEX colour, in text or as code, has a swatch beside it;
 * - a table whose header names materials, assets or colours is a materials table (its first
 *   column is the name of each); a table wider than the text scrolls in its own box;
 * - a top-level list item that starts with ⚠ or ! is a caution, not an item of the list;
 * - the first block of a list item is the item's text; what is written under it, after a blank
 *   line, is a paragraph of that item;
 * - an agent wraps its lines at a column, so a wrap joins two Latin words with a space and two
 *   Japanese ones with nothing, asked of the words on either side of it, past the marks
 *   around them ("Use the `foo`" + "tool" is "Use the foo tool").
 *
 * The blocks are drawn as children of whatever holds this component (an `article`).
 */

"use client"

import { Fragment, type CSSProperties, type ReactElement, type ReactNode } from "react"
import { Square, SquareCheck } from "lucide-react"
import { useTranslations } from "next-intl"
import type { Token, Tokens } from "./tokens"

export interface MarkdownProps {
  /** The document's blocks (`lexMarkdown`). */
  tokens: Token[]
  /** Opens a link of the document; left out, a link is its label with its address beside it. */
  openLink?(url: string): void
}

/** A heading a reader can jump to (h2 and h3; h4 and below are drawn as h3), in the order drawn. */
export interface MarkdownHeading { level: 2 | 3; text: string }

const HEX = /(#(?:[0-9a-fA-F]{6}|[0-9a-fA-F]{3}))\b/g
const IS_HEX = /^#(?:[0-9a-fA-F]{6}|[0-9a-fA-F]{3})$/
const REQUIREMENT = /\[(MUST NOT|MUST|PREFER)\]/g
const CAUTION = /^[\u26a0\uff01!]/
const MATERIALS = /material|素材|asset|color|colour/i
const SAFE_LINK = /^(?:https?:|mailto:)/i
// Whether a wrap is a space: Latin on both sides of it (the same rule as the deck viewer's).
const LATIN_END = /[A-Za-z0-9,.;:!?)\]"']/
const LATIN_START = /[A-Za-z0-9(["']/
const SOFT_BREAK = /[ \t]*\n[ \t]*/g
const ENTITIES: Record<string, string> = { amp: "&", lt: "<", gt: ">", quot: "\"", "#39": "'", apos: "'", nbsp: "\u00a0" }
const decode = (text: string) => text.replace(/&(amp|lt|gt|quot|#39|apos|nbsp);/g, (_, name: string) => ENTITIES[name])

const P = "mb-3 text-sm leading-[1.75] text-foreground-secondary"
const LIST = "mb-3 space-y-1 pl-5 text-sm leading-[1.75] text-foreground-secondary marker:text-foreground-muted"
const HEADING: Record<1 | 2 | 3, string> = {
  1: "surface-heading mb-4 border-b border-border pb-2 text-xl font-semibold leading-snug text-foreground",
  2: "surface-heading mb-2 mt-8 text-base font-semibold text-foreground first:mt-0",
  3: "surface-heading mb-1.5 mt-5 text-sm font-semibold text-foreground first:mt-0",
}
const CODE = "rounded bg-foreground/[0.06] px-1 py-0.5 font-mono text-xs wrap-anywhere"
const CHIP: Record<string, string> = {
  MUST: "bg-foreground/90 text-background font-semibold",
  "MUST NOT": "requirement-must-not bg-transparent text-foreground font-semibold border border-foreground/60",
  PREFER: "bg-transparent text-foreground/80 font-medium border border-dashed border-foreground/40",
}

interface Context {
  /** The name of a colour's swatch. */
  label(hex: string): string
  openLink?(url: string): void
}
/** Whether each wrap of one run of text is a space, taken in order. */
interface Breaks { spaces: boolean[]; at: number }

/** HEX codes in `text` with a swatch beside each. `label` names the swatch (English when left out). */
export function renderColorSwatches(text: string, label?: (hex: string) => string): (string | ReactElement)[] {
  return text.split(HEX).map((part, index) => (IS_HEX.test(part) ? swatch(part, label?.(part) ?? `Color ${part}`, `sw${index}`) : part))
}

function swatch(hex: string, name: string, key: string): ReactElement {
  return (
    <span key={key} className="inline-flex items-center gap-1">
      <span role="img" aria-label={name} className="inline-block h-3 w-3 flex-none rounded-full border border-foreground/20" style={{ backgroundColor: hex }} />
      <code className={CODE}>{hex}</code>
    </span>
  )
}

/* ── The text as the reader sees it ── */

interface LinkShape { label: string; safe: string | null; url: string | null }

function linkShape(token: Tokens.Link | Tokens.Image, opens: boolean): LinkShape {
  const safe = SAFE_LINK.test(token.href) ? token.href : null
  const label = token.type === "image" ? token.text || safe || "" : visible(token.tokens)
  // A bare address (an autolink) is its own label: it is shown once.
  const bare = !!safe && (label === safe || label === safe.replace(/^mailto:/i, ""))
  return { label, safe, url: safe && !opens && !bare ? safe : null }
}

/** What a run of inline tokens shows, with each wrap as "\n": the words beside a wrap decide it. */
function visible(tokens: Token[] | undefined, opens = false): string {
  return (tokens ?? []).map((token): string => {
    switch (token.type) {
      case "text":
        return "tokens" in token && token.tokens ? visible(token.tokens, opens) : decode(token.text).replace(SOFT_BREAK, "\n")
      case "html":
        return token.text.replace(SOFT_BREAK, "\n")
      case "escape":
        return token.text
      case "codespan":
        return token.text.replace(/\n/g, " ")
      case "strong": case "em": case "del":
        return visible((token as Tokens.Strong).tokens, opens)
      case "link": case "image": {
        const shape = linkShape(token as Tokens.Link | Tokens.Image, opens)
        return shape.label + (shape.url ? ` ${shape.url}` : "")
      }
      case "br": case "checkbox":
        return ""
      default:
        return "text" in token && typeof token.text === "string" ? token.text : ""
    }
  }).join("")
}

function breaksOf(tokens: Token[] | undefined, opens: boolean): Breaks {
  const flat = visible(tokens, opens)
  const spaces = [...flat.matchAll(/\n/g)].map((m) => LATIN_END.test(flat[m.index - 1] ?? "") && LATIN_START.test(flat[m.index + 1] ?? ""))
  return { spaces, at: 0 }
}

const joined = (text: string, breaks: Breaks) => text.replace(SOFT_BREAK, () => (breaks.spaces[breaks.at++] ? " " : ""))

/* ── Inline ── */

/** One run of text (a paragraph, an item, a cell, a heading): its wraps are decided once, then it is drawn. */
function run(tokens: Token[] | undefined, ctx: Context, key: string): ReactNode {
  return inlines(tokens ?? [], ctx, breaksOf(tokens, !!ctx.openLink), key)
}

function inlines(tokens: Token[], ctx: Context, breaks: Breaks, key: string): ReactNode[] {
  return tokens.map((token, i) => {
    const k = `${key}.${i}`
    switch (token.type) {
      case "text":
        if ("tokens" in token && token.tokens) return <Fragment key={k}>{inlines(token.tokens, ctx, breaks, k)}</Fragment>
        return <Fragment key={k}>{words(joined(decode(token.text), breaks), ctx, k)}</Fragment>
      case "html":
        // Raw HTML in the document is its text, never markup.
        return <Fragment key={k}>{joined(token.text, breaks)}</Fragment>
      case "escape":
        return <Fragment key={k}>{token.text}</Fragment>
      case "codespan":
        return code(token.text.replace(/\n/g, " "), ctx, k)
      case "strong":
        return <strong key={k} className="font-semibold text-foreground">{inlines((token as Tokens.Strong).tokens, ctx, breaks, k)}</strong>
      case "em":
        return <em key={k}>{inlines((token as Tokens.Em).tokens, ctx, breaks, k)}</em>
      case "del":
        return <del key={k}>{inlines((token as Tokens.Del).tokens, ctx, breaks, k)}</del>
      case "br":
        return <br key={k} />
      case "link": case "image":
        return link(token as Tokens.Link | Tokens.Image, ctx, breaks, k)
      case "checkbox":
        return checkbox((token as Tokens.Checkbox).checked, k)
      default:
        return "text" in token && typeof token.text === "string" ? <Fragment key={k}>{token.text}</Fragment> : null
    }
  })
}

/** Chips for the requirement marks, swatches for the colours. */
function words(text: string, ctx: Context, key: string): ReactNode[] {
  const out: ReactNode[] = []
  let last = 0
  for (const match of text.matchAll(REQUIREMENT)) {
    out.push(...renderColorSwatches(text.slice(last, match.index), ctx.label).map((part, j) => keyed(part, `${key}.${last}.${j}`)))
    const mark = match[1]
    out.push(
      <span key={`${key}.chip${match.index}`} role="img" aria-label={mark} className={`inline-flex items-center rounded px-1.5 py-0.5 align-baseline text-[11px] tracking-wide ${CHIP[mark]}`}>
        {mark}
      </span>,
    )
    last = match.index + match[0].length
  }
  out.push(...renderColorSwatches(text.slice(last), ctx.label).map((part, j) => keyed(part, `${key}.${last}.${j}`)))
  return out
}

const keyed = (part: string | ReactElement, key: string): ReactNode => <Fragment key={key}>{part}</Fragment>

function code(text: string, ctx: Context, key: string): ReactElement {
  if (IS_HEX.test(text.trim())) return swatch(text.trim(), ctx.label(text.trim()), key)
  return <code key={key} className={CODE}>{text}</code>
}

function link(token: Tokens.Link | Tokens.Image, ctx: Context, breaks: Breaks, key: string): ReactElement {
  const shape = linkShape(token, !!ctx.openLink)
  const label: ReactNode = token.type === "image" ? shape.label : inlines(token.tokens, ctx, breaks, key)
  const { safe, url } = shape
  if (safe && ctx.openLink) {
    const open = ctx.openLink
    return (
      <button key={key} type="button" title={safe} onClick={() => open(safe)} className="text-foreground underline decoration-foreground-muted underline-offset-2 hover:decoration-foreground">
        {label}
      </button>
    )
  }
  if (!url) return <span key={key} className={safe ? "break-all text-foreground" : undefined}>{label}</span>
  return (
    <Fragment key={key}>
      <span data-link-label="" className="text-foreground">{label}</span>
      <span data-link-url="" className="ml-1 break-all text-xs text-foreground-muted">{url}</span>
    </Fragment>
  )
}

function checkbox(checked: boolean, key: string): ReactElement {
  const Icon = checked ? SquareCheck : Square
  return <Icon key={key} className="mr-1.5 inline h-3.5 w-3.5 align-[-2px] text-foreground-muted" aria-hidden="true" />
}

/* ── Blocks ── */

function blocks(tokens: Token[], ctx: Context, key: string, depth: number): ReactNode[] {
  return tokens.map((token, i) => block(token, ctx, `${key}.${i}`, depth))
}

function block(token: Token, ctx: Context, key: string, depth: number): ReactNode {
  switch (token.type) {
    case "space": case "def":
      return null
    case "heading": {
      const heading = token as Tokens.Heading
      const level = Math.min(Math.max(heading.depth, 1), 3) as 1 | 2 | 3
      const Tag = `h${level}` as const
      return <Tag key={key} className={HEADING[level]}>{run(heading.tokens, ctx, key)}</Tag>
    }
    case "paragraph": case "text":
      return <p key={key} className={P}>{run(textTokens(token), ctx, key)}</p>
    case "list":
      return <Fragment key={key}>{list(token as Tokens.List, ctx, key, depth)}</Fragment>
    case "blockquote":
      return (
        <blockquote key={key} className="my-4 border-l-2 border-border-hover pl-4 italic text-foreground-muted">
          {blocks((token as Tokens.Blockquote).tokens, ctx, key, depth)}
        </blockquote>
      )
    case "code":
      return (
        <pre key={key} className="mb-3 overflow-x-auto whitespace-pre rounded-md border border-border bg-muted px-3 py-2.5 font-mono text-xs leading-relaxed text-foreground">
          <code>{(token as Tokens.Code).text}</code>
        </pre>
      )
    case "table":
      return table(token as Tokens.Table, ctx, key)
    case "hr":
      return <hr key={key} className="my-6 border-border" />
    case "html":
      // Raw HTML in the document is its text, never markup.
      return <p key={key} className={`${P} whitespace-pre-wrap`}>{(token as Tokens.HTML).text}</p>
    default:
      return "text" in token && typeof token.text === "string" && token.text.trim() ? <p key={key} className={P}>{token.text}</p> : null
  }
}

/** The inline tokens of a paragraph or a block of text (a text block without them is its own text). */
function textTokens(token: Token): Token[] {
  const tokens = "tokens" in token ? token.tokens : undefined
  if (tokens && tokens.length > 0) return tokens
  return [{ type: "text", raw: token.raw, text: "text" in token && typeof token.text === "string" ? token.text : "" } as Tokens.Text]
}

/** The mark a top-level item opens with when it is a caution (⚠, !), and its text without it. */
function caution(item: Tokens.ListItem): { mark: string; tokens: Token[] } | null {
  const first = item.tokens[0]
  if (!first || (first.type !== "text" && first.type !== "paragraph")) return null
  const inline = textTokens(first)
  const lead = inline[0]
  if (!lead || lead.type !== "text" || !CAUTION.test(lead.text)) return null
  const rest: Tokens.Text = { type: "text", raw: lead.raw, text: lead.text.slice(1).replace(/^\s+/, "") }
  return { mark: lead.text.charAt(0), tokens: [rest, ...inline.slice(1)] }
}

function list(token: Tokens.List, ctx: Context, key: string, depth: number): ReactNode[] {
  const out: ReactNode[] = []
  const first = typeof token.start === "number" ? token.start : 1
  let items: { item: Tokens.ListItem; index: number }[] = []
  const flush = () => {
    if (items.length === 0) return
    const k = `${key}.l${items[0].index}`
    const drawn = items.map(({ item, index }) => listItem(item, ctx, `${k}.${index}`, depth))
    if (token.ordered) {
      // Numbered from what is written: a list that picks up again after a table is numbered on.
      const start = first + items[0].index
      out.push(<ol key={k} start={start === 1 ? undefined : start} className={`list-decimal ${LIST} ${depth > 0 ? "mb-0 mt-1" : ""}`}>{drawn}</ol>)
    } else {
      out.push(<ul key={k} className={`list-disc ${LIST} ${depth > 0 ? "mb-0 mt-1" : ""}`}>{drawn}</ul>)
    }
    items = []
  }
  token.items.forEach((item, index) => {
    const mark = depth === 0 ? caution(item) : null
    if (!mark) {
      items.push({ item, index })
      return
    }
    flush()
    out.push(
      <div key={`${key}.c${index}`} data-caution="" className="mb-3 flex gap-2.5 rounded-md border-l-[3px] border-human bg-human/8 px-3 py-2 text-sm leading-[1.75] text-foreground-secondary">
        <span className="flex-none text-human-text">{mark.mark}</span>
        <div className="min-w-0">
          <p>{run(mark.tokens, ctx, `${key}.c${index}`)}</p>
          {blocks(item.tokens.slice(1), ctx, `${key}.c${index}`, depth + 1)}
        </div>
      </div>,
    )
  })
  flush()
  return out
}

function listItem(item: Tokens.ListItem, ctx: Context, key: string, depth: number): ReactElement {
  let text = 0
  return (
    <li key={key}>
      {item.tokens.map((token, i) => {
        const k = `${key}.${i}`
        if (token.type === "checkbox") return checkbox((token as Tokens.Checkbox).checked, k)
        if (token.type === "text" || token.type === "paragraph") {
          // The item's first text is the item; text under it is a paragraph of the item.
          const body = run(textTokens(token), ctx, k)
          return text++ === 0 ? <Fragment key={k}>{body}</Fragment> : <p key={k} className="mt-1.5">{body}</p>
        }
        if (token.type === "list") return <Fragment key={k}>{list(token as Tokens.List, ctx, k, depth + 1)}</Fragment>
        return block(token, ctx, k, depth + 1)
      })}
    </li>
  )
}

function table(token: Tokens.Table, ctx: Context, key: string): ReactElement {
  const materials = MATERIALS.test(token.header.map((cell) => visible(cell.tokens)).join(" ").slice(0, 100))
  const align = (cell: Tokens.TableCell): CSSProperties | undefined => (cell.align ? { textAlign: cell.align } : undefined)
  return (
    <div key={key} data-table-box="" className="mb-4 overflow-x-auto rounded-lg border border-border">
      <table data-materials={materials ? "" : undefined} className="w-full border-collapse text-sm">
        <thead className="bg-foreground/[0.04]">
          <tr>
            {token.header.map((cell, i) => (
              <th key={i} style={align(cell)} className="whitespace-nowrap border-b border-border px-3 py-2 text-left text-xs font-semibold uppercase tracking-wider text-foreground-secondary">
                {run(cell.tokens, ctx, `${key}.h${i}`)}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {token.rows.map((row, r) => (
            <tr key={r}>
              {row.map((cell, i) => (
                <td key={i} style={align(cell)} className={`border-b border-border px-3 py-2 align-top text-foreground-secondary ${materials && i === 0 ? "font-medium" : ""}`}>
                  {run(cell.tokens, ctx, `${key}.${r}.${i}`)}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

/** The document's h2 and h3, in the order `Markdown` draws them (`querySelectorAll("h2, h3")` finds the same). */
export function markdownHeadings(tokens: Token[]): MarkdownHeading[] {
  return tokens.flatMap((token): MarkdownHeading[] => {
    switch (token.type) {
      case "heading": {
        const heading = token as Tokens.Heading
        return heading.depth >= 2 ? [{ level: heading.depth === 2 ? 2 : 3, text: joined(visible(heading.tokens), breaksOf(heading.tokens, false)) }] : []
      }
      case "blockquote":
        return markdownHeadings((token as Tokens.Blockquote).tokens)
      case "list":
        return (token as Tokens.List).items.flatMap((item) => markdownHeadings(item.tokens))
      default:
        return []
    }
  })
}

/* ── The component ── */

export function Markdown({ tokens, openLink }: MarkdownProps) {
  const t = useTranslations("deckSurface.markdown")
  const ctx: Context = { label: (hex) => t("colour", { value: hex }), openLink }
  return <>{blocks(tokens, ctx, "m", 0)}</>
}
