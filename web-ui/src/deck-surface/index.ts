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

// The outline: the read-only parser (PR 2's slide titles) and the editing model.
export { parseOutline } from "./outline/outlineParser"
export type { OutlineEntry, OutlineSubItem, ProseEntry, SectionEntry, SlideEntry, SubItemKey } from "./outline/outlineParser"
// Used by components/deck/OutlineView.tsx and useOutlineEditor.ts until the outline panel replaces them.
export {
  blankLine,
  duplicateSlug,
  getDeckName,
  getSubItemText,
  newSection,
  newSlide,
  nextPlaceholderSlug,
  parseOutlineDocument,
  serializeOutline,
  setDeckName,
  setSectionTitle,
  setSlideMessage,
  setSubItemText,
} from "./outline/outlineDocument"
export type { OutlineDocument, OutlineNode, ProseNode, SectionNode, SlideNode } from "./outline/outlineDocument"
export { diffLines, diffStats } from "./outline/unifiedDiff"
export { buildOutlineEditMessage } from "./outline/outlineEditMessage"
export { insertAtChapterEnd, moveSlideInDocument, replaceNode } from "./outline/edits"
export type { SlideDropTarget } from "./outline/edits"
export { reconcileIds } from "./outline/editor"

// Shared with the chat input: Enter during an IME conversion is not a send.
export { useCompositionSafe } from "./ui/useCompositionSafe"
