// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * The shapes of the server's answers to `app_action` (sdpm/sdpm/tools/apps/deck.py and
 * gallery.py), and one check per answer. A check looks at the types, the lengths that must
 * agree and the fields this view reads, nothing else (design §8): an answer of another shape
 * (a newer view on an older server) is a failed reading, never a view that draws half of it.
 * Pure: host.ts and ports.ts both use these.
 */

export interface DeckPayload {
  deck_id: string
  name: string | null
  writable: boolean
  format: "pptx" | "html"
  slide_size: [number, number]
  slide_shape: [number, number] | null
  brief: string | null
  outline_text: string | null
  art_direction: string | null
  template: string | null
  slides: { slug: string; built: boolean; preview: string | null }[]
  check: { ok: boolean; errors: string[]; warnings: string[]; slugs: string[] } | null
  preview_environment: { status: "unavailable"; missing: string[]; install: string; note?: string } | null
  open: { file: boolean; folder: boolean } | null
}

export interface ComponentDetail {
  class: string
  bbox: { x: number; y: number; w: number; h: number } | null
  changed: boolean
  chars: number
}

export interface Box { x: number; y: number; width: number; height: number }

export type SlidePreviewPayload =
  | { slug: string; available: false }
  | {
    slug: string; available: true; kind: "svg"; stamp: string
    viewBox: string; bgFill: string; bgSvg: string | null; components: string[]; defs: string
    detail?: ComponentDetail[]; blocks?: Box[]
  }
  | { slug: string; available: true; kind: "image"; stamp: string; mimeType: string; data: string }

export interface BlocksPayload { slug: string; stamp: string | null; blocks: (Box & { html: string; check: number })[] }

export interface StylePartsPayload { head: string; prelude: string; slides: string[]; whole?: boolean }

export type ArtDirectionPayload =
  | { available: false; stamp: null }
  | ({ available: true; stamp: string } & StylePartsPayload)

export interface Choice { name: string; description: string; source: "builtin" | "user" }
export interface StylesPayload { styles: Choice[] }
export interface TemplatesPayload { templates: Choice[] }
export interface StylePreviewsPayload { previews: Record<string, StylePartsPayload>; missing: string[] }
export interface ReviewPayload { id: string; message: string }
export interface OutlineSavedPayload { replaced: boolean }

type Fields = Record<string, unknown>

const isObject = (v: unknown): v is Fields => typeof v === "object" && v !== null && !Array.isArray(v)
const isString = (v: unknown): v is string => typeof v === "string"
const isNumber = (v: unknown): v is number => typeof v === "number" && Number.isFinite(v)
const isBool = (v: unknown): v is boolean => typeof v === "boolean"
const orNull = (check: (v: unknown) => boolean) => (v: unknown) => v === null || check(v)
const isStrings = (v: unknown): v is string[] => Array.isArray(v) && v.every(isString)
const isPair = (v: unknown) => Array.isArray(v) && v.length === 2 && v.every(isNumber)
const isBox = (v: unknown): v is Box => isObject(v) && ["x", "y", "width", "height"].every((key) => isNumber(v[key]))
/** A share of the slide's side, as the Web UI reads a block's box (`parseBlockBoxes`). */
const isFraction = (v: unknown): v is number => isNumber(v) && v >= 0 && v <= 1
/** A box on the slide: a block whose box lies off it is not run. */
const isFractionBox = (v: unknown): v is Box => isObject(v) && ["x", "y", "width", "height"].every((key) => isFraction(v[key]))

const isCheck = (v: unknown) =>
  isObject(v) && isBool(v.ok) && isStrings(v.errors) && isStrings(v.warnings) && isStrings(v.slugs)
const isEnvironment = (v: unknown) =>
  isObject(v) && v.status === "unavailable" && isStrings(v.missing) && isString(v.install) && (v.note === undefined || isString(v.note))
const isOpen = (v: unknown) => isObject(v) && isBool(v.file) && isBool(v.folder)
const isSlide = (v: unknown) => isObject(v) && isString(v.slug) && isBool(v.built) && orNull(isString)(v.preview)

export function isDeckPayload(v: unknown): v is DeckPayload {
  return isObject(v)
    && isString(v.deck_id)
    && orNull(isString)(v.name)
    && isBool(v.writable)
    && (v.format === "pptx" || v.format === "html")
    && isPair(v.slide_size)
    && orNull(isPair)(v.slide_shape)
    && ["brief", "outline_text", "art_direction", "template"].every((key) => orNull(isString)(v[key]))
    && Array.isArray(v.slides) && v.slides.every(isSlide)
    && orNull(isCheck)(v.check)
    && orNull(isEnvironment)(v.preview_environment)
    && orNull(isOpen)(v.open)
}

const isDetail = (v: unknown) =>
  isObject(v) && isString(v.class) && isBool(v.changed) && isNumber(v.chars)
  && (v.bbox === null || (isObject(v.bbox) && ["x", "y", "w", "h"].every((key) => isNumber((v.bbox as Fields)[key]))))

export function isSlidePreview(v: unknown): v is SlidePreviewPayload {
  if (!isObject(v) || !isString(v.slug) || !isBool(v.available)) return false
  if (!v.available) return true
  if (!isString(v.stamp)) return false
  if (v.kind === "image") return isString(v.mimeType) && isString(v.data)
  if (v.kind !== "svg") return false
  return isString(v.viewBox) && isString(v.bgFill) && orNull(isString)(v.bgSvg) && isStrings(v.components) && isString(v.defs)
    && (v.detail === undefined || (Array.isArray(v.detail) && v.detail.length === v.components.length && v.detail.every(isDetail)))
    && (v.blocks === undefined || (Array.isArray(v.blocks) && v.blocks.every(isBox)))
}

export function isBlocks(v: unknown): v is BlocksPayload {
  return isObject(v) && isString(v.slug) && orNull(isString)(v.stamp)
    && Array.isArray(v.blocks) && v.blocks.every((b) => isObject(b) && isFractionBox(b) && isString(b.html) && isNumber(b.check))
}

const isParts = (v: unknown): v is StylePartsPayload =>
  isObject(v) && isString(v.head) && isString(v.prelude) && isStrings(v.slides) && v.slides.length > 0
  && (v.whole === undefined || isBool(v.whole))

export function isArtDirection(v: unknown): v is ArtDirectionPayload {
  if (!isObject(v) || !isBool(v.available)) return false
  return v.available ? isString(v.stamp) && isParts(v) : v.stamp === null
}

const isChoice = (v: unknown) =>
  isObject(v) && isString(v.name) && isString(v.description) && (v.source === "builtin" || v.source === "user")

export function isStyles(v: unknown): v is StylesPayload {
  return isObject(v) && Array.isArray(v.styles) && v.styles.every(isChoice)
}

export function isTemplates(v: unknown): v is TemplatesPayload {
  return isObject(v) && Array.isArray(v.templates) && v.templates.every(isChoice)
}

export function isStylePreviews(v: unknown): v is StylePreviewsPayload {
  return isObject(v) && isObject(v.previews) && Object.values(v.previews).every(isParts) && isStrings(v.missing)
}

export function isReview(v: unknown): v is ReviewPayload {
  return isObject(v) && isString(v.id) && isString(v.message)
}

export function isOutlineSaved(v: unknown): v is OutlineSavedPayload {
  return isObject(v) && isBool(v.replaced)
}
