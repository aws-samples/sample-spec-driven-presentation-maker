// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * The sites that keep a colour of their own instead of a token (colour-tokens.test.ts fails on
 * any other). `file` is relative to src. In a component, and in an `@apply` of a stylesheet
 * (app/globals.css and what it imports: the deck surface's surface.css), `match` is the whole
 * class, with its variants and opacity, or the colour literal; in a declaration of a stylesheet
 * it is the declaration that holds a literal, written `selector { property }`. `count` is how
 * many times `match` is in the file: a site that goes, or a second one that appears, fails the
 * test.
 *
 * `fixed` is on purpose: the colour is right in every theme. `pending` is today's value kept
 * because the token that fits would change what is seen; each is a decision still to make.
 *
 * `not-a-colour` is a word the test takes for a colour and that names something else. A string
 * that is a CSS colour name and nothing else fails wherever it stands, so the id of a theme
 * called `violet` is listed with `entries("not-a-colour", …)`, its reason saying what the word
 * names. It is no decision about a colour: a count of the fixed colours leaves it out.
 *
 * Tailwind does not read src/test (`@source not` in app/globals.css): a class named here, in
 * an entry or in a reason, builds nothing.
 */
export type FixedColour = {
  file: string
  match: string
  count: number
  kind: "fixed" | "pending" | "not-a-colour"
  reason: string
}

// fixed
const OVER_PICTURE = "Drawn over a slide or asset thumbnail, so it must read on any picture"
const SLIDE_GROUND = "The ground a slide or preview is shown on, or a stand-in for a slide"
const PRESENTING = "Presenting: outside the app's chrome, black surround in every theme"
const BACKDROP = "Backdrop that dims what is behind it; the uneditable ui/dialog.tsx and ui/sheet.tsx use black too"
const SHADOW = "Shadow: black, or the light scheme's near-black, in every theme; no breakage was measured in six themes"
const DARK_SHADOW =
  "Shadow of the dark scheme: black, with a white top highlight or a white 1px ring at 6 to 10% (the ring of " +
  "--storyboard-shadow has the value of --storyboard-rule); both stay as they are, and no breakage was measured in six themes"
const SWATCH_HAIRLINE = "Hairline around a swatch of an arbitrary colour"
const MASK = "Alpha mask, not a colour"
const LIGHT_DECORATION = "Decoration of the light scheme; it did not break on any tinted ground that was tried"
const NO_DOCUMENT = "Fallback when there is no document to read the token from"

// pending
const TOAST_TEXT = "Error toast text is red-300; text-danger-text (red-400) would darken it"
const ALERT_TEXT =
  "Alert text is red-600 in the light scheme and red-400 in the dark one; text-danger-text is red-400 in both, paler on a light ground"
const DISCARD_HOVER = "Hover tint is red-50 / red-950; hover:bg-danger/10 is a different tint"
const CHECK_ON_BRAND = "White on bg-brand-teal; text-primary-foreground would make the check mark visible in the dark scheme"
const SWITCH_THUMB = "The switch thumb is white in both schemes; bg-background would darken it in the dark scheme"
const KEY_ON_HUMAN = "Key outline on the human fill is black at 20%; human-ink at 20% is a slightly different line"
const SIGN_IN_TEXT = "gray-500; text-muted-foreground is a different grey"
const MCP_OK = "The connected green is its own value; success (green-500) or agent-content is a different green"
const WHITE_IN_BOTH =
  "White at a low alpha in both schemes, invisible on a light ground; overlay at the same share would show it in the light scheme"
const THEME_COLOUR = "The browser's theme colour is near the ground, not equal to it; the ground token would change it"
const VEIL_UNDER_THEME_TEXT =
  "Black veil at 60% over a template thumbnail whose label is text-foreground: the ground is fixed and the words " +
  "follow the scheme, so the light scheme puts near-black words on it; a fixed pair or a token pair changes what is seen"

const entries = (
  kind: FixedColour["kind"],
  reason: string,
  file: string,
  matches: (string | [match: string, count: number])[],
): FixedColour[] =>
  matches.map((item) => {
    const [match, count] = typeof item === "string" ? [item, 1] : item
    return { file, match, count, kind, reason }
  })

const fixed = (reason: string, file: string, ...matches: (string | [string, number])[]) =>
  entries("fixed", reason, file, matches)
const pending = (reason: string, file: string, ...matches: (string | [string, number])[]) =>
  entries("pending", reason, file, matches)

const CSS = "app/globals.css"
const SURFACE_CSS = "deck-surface/surface.css"

export const FIXED_COLOURS: FixedColour[] = [
  ...fixed(
    OVER_PICTURE,
    "components/deck/DeckCard.tsx",
    "border-white/60",
    "bg-black/40",
    "hover:border-white",
    ["bg-black/45", 2],
    ["text-white/80", 2],
    "hover:text-white",
    "bg-black/50",
    "oklch(0.55 0.15 160 / 0.35)",
    "oklch(0.9 0.1 160)",
  ),
  ...fixed(OVER_PICTURE, "components/assets/TrayTile.tsx", "border-white", "bg-black/30", "rgba(0,0,0,.12)"),
  ...fixed(OVER_PICTURE, "components/deck/SlideCarousel.tsx", "text-white/30", "group-hover:text-white/50"),
  ...fixed(
    OVER_PICTURE,
    SURFACE_CSS,
    ".review-hd-nw, .review-hd-ne, .review-hd-se, .review-hd-sw { background }",
    ".review-hd-n::after, .review-hd-s::after, .review-hd-e::after, .review-hd-w::after { background }",
  ),

  ...fixed(SLIDE_GROUND, "components/deck/HtmlDeckPlayer.tsx", ["bg-black", 4]),
  ...fixed(SLIDE_GROUND, "components/deck/AnimatedSlidePreview.tsx", "bg-black", "#000"),
  ...fixed(SLIDE_GROUND, "components/deck/HtmlBlockFrames.tsx", "bg-white"),
  ...fixed(SLIDE_GROUND, "components/deck/StyleCard.tsx", "bg-black/20"),
  ...fixed(SLIDE_GROUND, "app/(authenticated)/styles/page.tsx", "bg-black/20"),
  ...fixed(SLIDE_GROUND, "components/assets/BackgroundToggle.tsx", ["bg-white", 2], "bg-neutral-900", "#d4d4d4", "#ffffff"),
  ...fixed(
    SLIDE_GROUND,
    "lib/utils.ts",
    "oklch(0.28 0.04 ${h1})",
    "oklch(0.22 0.03 ${h2})",
    "oklch(0.18 0.02 ${h3})",
    "oklch(0.14 0.01 ${h1})",
    "oklch(0.11 0.005 260)",
  ),
  ...fixed(SLIDE_GROUND, "components/deck/SlideCarousel.tsx", "oklch(0.14 0.01 260 / ${0.8 - i * 0.1})"),
  ...fixed(SLIDE_GROUND, CSS, ".slide-skeleton { background }", ".slide-skeleton::after { background }"),

  ...fixed(
    PRESENTING,
    "components/deck/HtmlDeckPlayer.tsx",
    "text-neutral-300",
    "hover:bg-white/10",
    "hover:text-white",
    "text-neutral-400",
  ),
  ...fixed(PRESENTING, "components/deck/PresentView.tsx", "bg-black", "text-neutral-300"),
  ...fixed(
    PRESENTING,
    "components/deck/HtmlSpeakerView.tsx",
    "#000",
    "#555",
    "#2a2a2a",
    ["#eee", 2],
    "#161616",
    ["#aaa", 4],
    "#333",
    "#777",
  ),

  ...fixed(BACKDROP, "components/ConfirmDialog.tsx", "bg-black/70"),
  ...fixed(BACKDROP, "app/(authenticated)/templates/page.tsx", "bg-black/70"),
  ...fixed(BACKDROP, "components/assets/BeforeAfter.tsx", "bg-black/70"),
  ...fixed(BACKDROP, "components/chat/SnippetInput.tsx", "bg-black/50"),
  ...fixed(BACKDROP, "components/chat/StyleChatShell.tsx", "bg-black/60"),
  ...fixed(BACKDROP, "components/chat/ChatPanelShell.tsx", "bg-black/60"),
  ...fixed(BACKDROP, "components/assets/AddAssetsDialog.tsx", "bg-black/30", "dark:bg-black/50"),
  ...fixed(BACKDROP, CSS, ".storyboard-drawer-scrim { background }"),

  ...fixed(SHADOW, "components/StyleSlidePreview.tsx", "rgba(0,0,0,0.2)", "rgba(0,0,0,0.26)"),
  ...fixed(SHADOW, "deck-surface/comments/ReviewToolHint.tsx", "oklch(0_0_0/35%)"),
  ...fixed(SHADOW, "deck-surface/comments/ReviewSlideCta.tsx", "oklch(0_0_0/30%)"),
  ...fixed(SHADOW, "components/deck/SearchResultsGrid.tsx", "oklch(0_0_0/40%)"),
  ...fixed(SHADOW, "components/deck/SlideCarousel.tsx", "oklch(0_0_0/30%)"),
  ...fixed(SHADOW, "components/chat/StyleChatShell.tsx", "oklch(0 0 0 / 30%)"),
  ...fixed(SHADOW, "components/chat/ChatPanelShell.tsx", "oklch(0 0 0 / 30%)"),
  ...fixed(
    DARK_SHADOW,
    CSS,
    ":root { --shadow-card }",
    ":root { --shadow-sheet }",
    ":root { --shadow-float }",
    ":root { --shadow-lift }",
    ":root { --shadow-slide }",
    ":root { --storyboard-shadow }",
  ),
  ...fixed(
    SHADOW,
    CSS,
    '[data-theme="light"] { --shadow-card }',
    '[data-theme="light"] { --shadow-lift }',
    '[data-theme="light"] { --shadow-sheet }',
    '[data-theme="light"] { --shadow-float }',
    '[data-theme="light"] { --shadow-slide }',
    ".storyboard-drawer { box-shadow }",
  ),
  ...fixed(
    SHADOW,
    SURFACE_CSS,
    ".review-card { box-shadow }",
    '.review-card[data-mode="peek"] { box-shadow }',
    '.review-card[data-mode="edit"] { box-shadow }',
  ),

  ...fixed(SWATCH_HAIRLINE, "app/(authenticated)/templates/page.tsx", "ring-black/10"),
  ...fixed(SWATCH_HAIRLINE, "components/deck/TemplatePickerSection.tsx", "ring-black/10"),
  ...fixed(SWATCH_HAIRLINE, "components/chat/SlashTokenReflection.tsx", "border-black/10", "ring-black/10"),

  ...fixed(MASK, "components/SdpmMark.tsx", "#fff", ["#000", 2]),
  ...fixed(MASK, CSS, ".team-action-btn::before { -webkit-mask }", ".team-action-btn::before { mask }"),

  ...fixed(LIGHT_DECORATION, CSS, '[data-theme="light"] { --entry-action-spectrum }', '[data-theme="light"] { --glow }'),

  ...fixed(NO_DOCUMENT, "components/deck/agentAnimation.ts", "oklch(0.6 0 0)"),

  ...pending(TOAST_TEXT, "app/(authenticated)/styles/page.tsx", "text-red-300"),
  ...pending(TOAST_TEXT, "app/(authenticated)/templates/page.tsx", "text-red-300"),
  ...pending(TOAST_TEXT, "app/(authenticated)/assets/page.tsx", "text-red-300"),
  ...pending(ALERT_TEXT, "components/chat/SessionPickerDialog.tsx", "text-red-600", "dark:text-red-400"),
  ...pending(ALERT_TEXT, "components/chat/ChatPanel.tsx", ["text-red-600", 2], ["dark:text-red-400", 2]),
  ...pending(DISCARD_HOVER, "components/chat/SessionPickerDialog.tsx", "hover:bg-red-50", "dark:hover:bg-red-950"),
  ...pending(CHECK_ON_BRAND, "components/chat/ForkProgressCard.tsx", "text-white"),
  ...pending(SWITCH_THUMB, "components/chat/SessionPickerDialog.tsx", "bg-white"),
  ...pending(SWITCH_THUMB, "components/chat/ChatPanel.tsx", "bg-white"),
  ...pending(KEY_ON_HUMAN, "deck-surface/comments/ReviewToolButton.tsx", "border-black/20"),
  ...pending(KEY_ON_HUMAN, "deck-surface/comments/ReviewSlideCta.tsx", "group-hover/cta:border-black/20"),
  ...pending(SIGN_IN_TEXT, "components/auth/AuthProvider.tsx", "text-gray-500"),
  ...pending(
    MCP_OK,
    "components/chat/McpStatusBar.tsx",
    "oklch(0.72 0.15 155)",
    "oklch(0.72 0.15 155 / 6%)",
    "oklch(0.72 0.15 155 / 18%)",
  ),
  ...pending(WHITE_IN_BOTH, CSS, ".chat-resize-handle::after { background }"),
  ...pending(WHITE_IN_BOTH, "components/deck/SpecWaiting.tsx", "oklch(1 0 0 / 25%)"),
  ...pending(WHITE_IN_BOTH, "deck-surface/comments/ReviewSlideCta.tsx", "oklch(1_0_0/10%)"),
  ...pending(VEIL_UNDER_THEME_TEXT, "components/deck/TemplatePickerSection.tsx", "bg-black/60"),
  ...pending(THEME_COLOUR, "components/AppearanceProvider.tsx", "#1a1a1c", "#f8f7f2"),
  ...pending(THEME_COLOUR, "app/layout.tsx", "#1a1a1c"),
]
