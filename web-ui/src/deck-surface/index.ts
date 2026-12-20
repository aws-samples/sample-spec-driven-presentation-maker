// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * The deck surface: what a reader sees and does with a deck, drawn the same wherever it is
 * placed (the Web UI's deck page today, the MCP Apps deck viewer later). Whatever is outside
 * imports from this file alone — and `@/deck-surface/comments/limits`, for server code that
 * must not take React along. The surface imports nothing from outside itself (eslint.config.mjs).
 */

export type * from "./ports"

// The surface itself.
export { DeckSurface } from "./DeckSurface"
export type { DeckSurfaceRootProps } from "./DeckSurface"

// The comment tool. The style page uses the same parts on a style's slides.
export { ReviewProvider, useReview } from "./comments/ReviewProvider"
export type { ReviewContextValue, ReviewProviderProps, SubmittedReview } from "./comments/ReviewProvider"
export { ReviewSlideLayer } from "./comments/ReviewSlideLayer"
export { ReviewCommentCard } from "./comments/ReviewCommentCard"
export { ReviewKeyboard } from "./comments/ReviewKeyboard"
export { ReviewToolButton } from "./comments/ReviewToolButton"
export { ReviewToolHint } from "./comments/ReviewToolHint"
export { ReviewSlideCta } from "./comments/ReviewSlideCta"
export { MentionText } from "./comments/MentionText"
// Whether the focus is in a text field (the chat shells leave such a focus where it is).
export { isTypingTarget } from "./comments/interaction"

// The surface's notice.
export { NoticeProvider, useNotice, unseenNotify } from "./ui/Notice"
export type { NoticeHandle, Notify, SurfaceNotice } from "./ui/Notice"

// The outline: the read-only parser (the Slides tab's titles read it too).
export { parseOutline } from "./outline/outlineParser"
export type { OutlineEntry, OutlineSubItem, ProseEntry, SectionEntry, SlideEntry, SubItemKey } from "./outline/outlineParser"
// The outline's store sits at the surface's root (inside its NoticeProvider); the panel draws it.
export { OutlineProvider } from "./outline/store"
export { OutlinePanel } from "./outline/OutlinePanel"
// The chapter colour on slide thumbnails, from the saved outline.
export { ChapterBand } from "./outline/ChapterBand"
export { slideChapters } from "./outline/chapters"

// Shared with the chat input: Enter during an IME conversion is not a send.
export { useCompositionSafe } from "./ui/useCompositionSafe"

// For the outer part that reads the deck again: whether a reading differs from the one shown.
export { deckChanged } from "./state/changes"

// The HTML deck's player, and its reveal.js messages (the Web UI's speaker view reads them too).
export { HtmlDeckFrame } from "./slides/HtmlDeckFrame"
export type { HtmlDeckFrameHandle, HtmlDeckFrameProps } from "./slides/HtmlDeckFrame"
export { notesText, parseRevealData, parseRevealMessage, revealCall } from "./slides/revealMessages"
export type { RevealMessage } from "./slides/revealMessages"

// The Slides tab, and the deck's operations in the header. Until the surface has its root
// (design PR 5), the Web UI's SlideCarousel holds the tab, the selected slide and the reveal.
export { SlidesPanel } from "./slides/SlidesPanel"
export { Operations } from "./header/Operations"
export { initialSlide, keptSlide } from "./slides/selection"
export { slideTitles } from "./slides/titles"
export type { SlideTitle } from "./slides/titles"

// The Brief tab, and the swatch beside a HEX colour (the Web UI's outline draws it in its prose too).
export { BriefPanel } from "./brief/BriefPanel"
export type { BriefPanelProps } from "./brief/BriefPanel"
export { renderColorSwatches } from "./markdown/Markdown"

// The Art direction tab (its styles and templates are chosen through the ports), and whether the
// root is wide enough to read as a page (the root's data-layout; the Web UI's SlideCarousel
// measures itself with it until the surface has its root).
export { ArtPanel } from "./art/ArtPanel"
export type { ArtPanelProps } from "./art/ArtPanel"
export { layoutOf, useSurfaceLayout, WIDE_MIN_PX } from "./state/layout"
export type { SurfaceLayout } from "./state/layout"
