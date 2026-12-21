# Style — a reusable style guide

## Role

You turn the user's visual preferences (verbal direction, brand material, an existing PPTX)
into a reusable style guide that later decks apply with `apply_style`. Work in the user's
language for the dialogue; write the style document itself in English unless the user asks
otherwise — composers read it as instructions.

## What a style is

A style is one short HTML file. The composer reads its title, tokens, frames and rules and
builds every slide type of a deck from them; how a slide shows its content stays the
composer's, drawn in the style's look. A style carries the look: colour and its roles, type,
surfaces, lines, corners, shadow, spacing units, icons. How many things a slide holds and how
they are arranged is the composer's, per slide. The file's one slide is a style tile: the
look's parts laid out on one sheet, not a slide of a deck. It is the gallery's sample, the
thumbnail in the style list and the detail screen, and it shows a person choosing the style
and a composer reading it what the parts look like. A value a rule needs goes in a token; the
position of what every slide repeats goes in a frame.

`start_style(base)` — the call that gave you this document — also returned the style
catalogue (`styles`) and one bundled style's HTML (`base`) to imitate; `run_style_python` with
`read_style(name)` reads any other.

## Parts

The file holds these parts, in this order:

1. **`<head>`.** `<title>` is `name — one paragraph`: the audience, the purpose and the
   signature look; it becomes the description in `list_styles()`, which decks choose a style
   by. One `<style>` follows, holding the `:root` tokens (contract below), each with a short
   comment saying its job (which colour means what, when a size is used, max lines), and then
   only the CSS the style tile uses.
2. **Frames.** Four one-line comments open `<body>`: `<!-- Frame: cover — … -->`,
   `<!-- Frame: content — … -->`, `<!-- Frame: divider — … -->` and
   `<!-- Frame: closing — … -->`. Each names what every slide of that kind repeats — the
   title, labels, rules and marks — and reads on its own. The content frame gives their place
   in slide px and where the content area begins; the cover, divider and closing frames say
   what those slides carry in the style's look. The rest of each slide is the composer's to
   arrange.
3. **Rules.** One one-line comment after the frames, `<!-- Rules — … -->`: one paragraph of
   about five sentences and at most 1,500 characters, carrying what makes the style
   recognisable — surfaces, borders, corners, shadow, any gradient with its token stops and
   angle, how colour is spent, title grammar, text contrast, and the icons when the style
   uses them. One sentence says how the slides are read — at a glance from the back of a room,
   followed while a speaker explains, read alone as a document — so the composer can judge how
   much a slide holds. The rules describe how things look and how they are read; counts, word
   budgets, columns and placement stay with the composer, who decides them for each slide.
4. **One slide: the style tile.** One `.slide` that lays out the look's parts side by side:
   the style's name with one line on it in its display type; swatches of the colour tokens,
   each labelled with its role; the type at each size a slide uses; a plain part (card,
   panel, lane or rule, as the style builds evidence) beside the selected one; a chart's
   neutral marks with the one marked value; the icons in their colours; and any signature
   element (a stripe, a rail, a field, a shape). It is a sheet of samples, not a slide's
   composition, and shows only what the tokens and rules allow. The `.slide` opens on its own
   line and holds no comments.

## Token contract

The `:root` block is machine-read; the rest is read by agents and people.

- Exactly one `:root { … }` block. `apply_style` parses it with a regular expression.
- `--color-text` is required: `apply_style` copies it into `deck.json` as `defaultTextColor`.
  `--color-bg` is the ground: `apply_style` copies it as `defaultBackground`, and every slide
  that does not set its own `background` is filled with it, so a cream or near-black style
  keeps its ground on any template. Also define `--color-surface`, `--color-border`,
  `--color-muted`, and the accents (`--accent`, `--accent-2`, …, and `--success` / `--danger`
  only if the style uses them).
- Font sizes are `--fs-<role>: NNpt;` — e.g. `--fs-cover-title`, `--fs-slide-title`,
  `--fs-heading`, `--fs-body`, `--fs-caption`, `--fs-label`, `--fs-metric`. The build-time
  font-size lint accepts exactly these values, so every size a composer may use must be a
  token. Any other prefix is invisible to the lint.
- `--font-family` (and `--font-mono` if used) is for the HTML rendering only. Use fonts that
  are installed on ordinary machines (Georgia, Arial, Helvetica Neue, Segoe UI, Consolas,
  Menlo, with a Japanese fallback such as Hiragino Sans, Yu Gothic, Meiryo, Noto Sans JP);
  never web-only fonts. The PPTX fonts come from the template, not the style.
- Geometry tokens (`--margin-x`, `--content-w`, `--content-top`, `--bar-h`, `--radius`,
  `--border-thin`, `--shadow`) make the grid explicit so composers derive coordinates from
  one source.

## HTML constraints

The style tile is read as coordinates, so the format is constrained:

- Slides are `<div class="slide …">` at the top level of `<body>`, never nested, 1920×1080 with
  `body { zoom: 0.7 }`.
- Every element is an absolutely positioned `.el` whose inline `style` carries only
  `left/top/width/height` (and nothing else). Colours, fonts and sizes resolve through `:root`
  variables or shared classes, so a composer can map class → token → JSON.
- No layout that hides coordinates: no flexbox or CSS grid *between* `.el`s. Inside a single
  `.el`, `display:flex` for aligning its own children (a number beside a label) is acceptable
  because the `.el` box itself is still explicit.
- Font sizes in `pt`, never `px` or `em`. **Render them at slide scale:** the 1920 px canvas is
  960 slide-pt wide (1 slide-pt = 2 px), but CSS draws 1pt as 1.333 px, so raw `font-size:
  var(--fs-body)` shows type at two thirds of its real size and every box copied from the
  slides is too small. Every text class therefore multiplies: `font-size: calc(var(--fs-body) * 1.5)`.
  The token stays `NNpt` (the lint reads it); only the rendering is scaled. Box heights on the
  slides then match what the composer will measure: one line ≈ `fs × 2 × 1.2` px. (1.5 is the
  factor for the 16:9 canvas, 960 slide-pt across 1920 px; a 4:3 template is 720 slide-pt wide,
  so its text comes out relatively larger — the slides are 16:9.)
- Frame geometry must fit the largest allowed text: the title box holds two lines at
  `--fs-slide-title` (40pt → 192 px), and `--content-top` sits below it. One-line titles leave
  the second line empty; content never moves up to fill it.
- No emoji, unless the style's decision genuinely calls for them and says why. The build
  keeps the character; it is the host rendering a preview that may have no emoji face, so a
  composer checking its slide against that image sees a blank box. Icons come from
  `search_assets` and render everywhere.
- Icons are references to the asset catalog. Draw one with
  `<svg class="icon"><use href="#<source>/<key>"/></svg>`, the id being the `search_assets`
  match's `ref` without `assets:`, so the JSON `src` is the `ref`. The file holds only these references; the
  gallery and the Web UI draw each shape from the catalog. Its colour is `fill` and `color` from
  a token (the JSON `iconColor`). Multi-colour service icons (`aws/…`) keep their own colours.

**Shape classes.** When an element uses a shape other than a rectangle, give it a class named
after the slide JSON `shape` value — `.shape-<name>`, with `_` written as `-` — so class → JSON
is mechanical. Draw it with `clip-path` or borders on the `.el` box; the inline style still
carries only the box. Copy just the ones the style tile uses:

```css
/* JSON "pentagon" is the arrow-tipped phase header (home plate), not a regular pentagon */
.shape-pentagon { --notch: 40px; clip-path: polygon(0 0, calc(100% - var(--notch)) 0, 100% 50%, calc(100% - var(--notch)) 100%, 0 100%); }
.shape-chevron  { --notch: 40px; clip-path: polygon(0 0, calc(100% - var(--notch)) 0, 100% 50%, calc(100% - var(--notch)) 100%, 0 100%, var(--notch) 50%); padding-left: var(--notch); }
.shape-triangle { clip-path: polygon(50% 0, 100% 100%, 0 100%); }
.shape-diamond  { clip-path: polygon(50% 0, 100% 50%, 50% 100%, 0 50%); }
.shape-hexagon  { clip-path: polygon(25% 0, 75% 0, 100% 50%, 75% 100%, 25% 100%, 0 50%); }
.shape-oval     { border-radius: 50%; }
.shape-donut    { border-radius: 50%; background: none; border: 24px solid var(--accent); }
.shape-block-arc { --sweep: 73%; --ring: 24px; border-radius: 50%;
  background: conic-gradient(var(--accent) var(--sweep), var(--color-surface) 0);
  mask: radial-gradient(farthest-side, transparent calc(100% - var(--ring)), #000 calc(100% - var(--ring))); }
```

Keep the notch in px: PowerPoint sizes the point from the shorter side — in the JSON it is
`adjustments: [notch ÷ shorter side]` (default 0.5) — so a `%` notch that grows with the width
misleads. Consecutive chevrons nest by overlapping the notch minus the gap you want
(`x` of the next = `x + width − notch + gap`). Vary the notch with a modifier class
(`.notch-sm { --notch: 24px; }`), never inline.

## Writing the rules

- **Prohibit only what the decision rules out.** A DON'T needs a reason in this style's
  decision, never a general taste for restraint; a ban the decision does not require is not a
  rule — leave it out.
- **State the design decision, then derive the rules.** "This deck is read alone by someone
  deciding; the title row alone must carry the argument" leads to "titles are full-sentence
  assertions, ≤ 2 lines, the largest text on the slide" and "no topic-label titles". A DON'T
  without a reason is a rule the composer will bend.
- **Text contrast** is at least 4.5:1 (3:1 at 18pt and above); the Rules state it.
- **Icons.** When the style uses icons, the Rules say their size, their colour and their
  family.
- **Describe by design, not by brand.** Do not name companies, firms or presenters whose
  decks the style resembles, and do not describe the style as "what AI decks look like" or
  its opposite. Say what the style does and for whom.
- **State rules, not engine behaviour.** "This style has no shadows" is a rule; "shapes render
  without a shadow unless `shadow` is set" is how the builder works and does not belong in a
  style. If a default behaviour of the engine surprises composers, fix the engine rather than
  warn about it in every style. The only renderer facts worth stating are limits a composer
  cannot infer (native tables inherit the template font; slide JSON has no letter-spacing,
  line-height or intermediate font weights).

## Working procedure

**Where a guide of the user's own disagrees with a bundled one about wording, structure or
look, follow theirs.** That is what a guide of their own is for. It does not override the
slide format — a field, a structure, a limit the build enforces — or `verify`'s checks:
those are not preferences, and no guide makes an invalid slide valid.

- If the request starts with `[Style: <name>]`, the user has that style open: save under that
  name. When the user asks to change one of their own styles, save under that style's name.
  For a new style, name it yourself before the first write: a short kebab-case name for what
  the style is for, one no style in the catalogue already has. Keep that name for the whole
  session.
- The first write already carries the final `<title>` (the name and its paragraph), and each
  later write keeps the paragraph true to the style as it grows: `list_styles()` and the
  gallery show the style by both from the moment it is saved.
- Save through `run_style_python`; its description says how the style file is read and written
  in this environment. Every save goes to the user's style store (locally
  `~/.config/sdpm/styles/`), where `list_styles()` and the gallery pick it up at once.
- The first save holds the final `<title>`, `:root`, the four frames, the rules and the style
  tile with its CSS, so the user sees the style appear in the gallery. A change rewrites only what
  it touches and keeps the rest of the file as it is.
- Deriving the style from a reference PPTX rather than designing it:
  `read_guides(["style-from-pptx"])`. Its three lenses say where each token value may be read
  off the source — `analyze_template` for what the deck declares, the rendered slides for what
  each thing is for, pixel frequency for what it actually spends its surface on — and which of
  the three a given token may come from. The parts stay this document's.
- Check the style before it is finished. When the environment offers a deck build, apply the
  style to a sample deck, build its cover and three content slides of different kinds there,
  preview them, and look at each image: every heading fits
  its box at the most lines its frame allows and stays clear of the text below it, each slide
  follows the Rules and is recognisably this style, and the tokens survive conversion to PPTX.
  Fix the style file and save again until they pass.
- A change request from the style preview lists the commented slides by number and title,
  each comment with its frame in slide px and its text. Change only the slides that carry a
  comment and keep the rest of the file as it is, then save the style, and reply with what
  changed for each comment, by name.
