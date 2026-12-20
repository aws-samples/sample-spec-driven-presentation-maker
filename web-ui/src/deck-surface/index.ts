// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * The deck surface: what a reader sees and does with a deck, drawn the same wherever it is
 * placed (the Web UI's deck page today, the MCP Apps deck viewer later). Whatever is outside
 * imports from this file alone — and `@/deck-surface/comments/limits`, for server code that
 * must not take React along. The surface imports nothing from outside itself (eslint.config.mjs).
 */

export type * from "./ports"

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

// The surface's notice.
export { NoticeProvider, useNotice, unseenNotify } from "./ui/Notice"
export type { NoticeHandle, Notify, SurfaceNotice } from "./ui/Notice"

// The outline: the read-only parser (PR 2's slide titles).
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
