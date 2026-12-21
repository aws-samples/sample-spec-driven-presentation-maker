// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * The deck surface: what a reader sees and does with a deck, drawn the same wherever it is
 * placed (the Web UI's deck page, the MCP Apps deck viewer). Whatever is outside imports from
 * this file alone — and `@/deck-surface/comments/limits`, for server code that must not take
 * React along. The surface imports nothing from outside itself (eslint.config.mjs).
 *
 * Exported is what is used outside the surface: the surface itself and its ports' types, the
 * comment tool's parts (the style page draws them on a style's slides, the chat's cards read
 * them), and a few rules and the HTML deck's player that the Web UI's other pages share.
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
// What the comment tool's provider is handed to show a notice with (the style page passes its toasts).
export type { NoticeHandle, Notify, SurfaceNotice } from "./ui/Notice"
// A slide's name in the chat's request card, as the Slides tab names it.
export { slideTitles } from "./slides/titles"
export type { SlideTitle } from "./slides/titles"

// Shared with the chat input: Enter during an IME conversion is not a send.
export { AutosizeTextarea } from "./ui/AutosizeTextarea"
export { useCompositionSafe } from "./ui/useCompositionSafe"

// The style frames' Content-Security-Policy: the Web UI's own style frames (styles page, chat picker) carry it too.
export { STYLE_FRAME_POLICY, styleFrameDoc } from "./ui/styleFrame"

// For the outer part that reads the deck again: whether a reading differs from the one shown.
export { deckChanged } from "./state/changes"

// The HTML deck's player, and its reveal.js messages (the Web UI's present page and speaker view read them too).
export { HtmlDeckFrame } from "./slides/HtmlDeckFrame"
export type { HtmlDeckFrameHandle, HtmlDeckFrameProps } from "./slides/HtmlDeckFrame"
export { notesText, parseRevealData, parseRevealMessage, revealCall } from "./slides/revealMessages"
export type { RevealMessage } from "./slides/revealMessages"
