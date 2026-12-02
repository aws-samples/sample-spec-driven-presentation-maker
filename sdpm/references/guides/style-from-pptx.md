---
description: "Read when a style must be derived from an existing PPTX — how to read the source's real tokens from its theme XML, its rendered slides and their pixel frequencies, and which of the three a given token may come from"
tags: [style, orchestrator, translate]
---

# A style from a PPTX

What a style *is*, and the parts it must have, is the `style` workflow's; this guide does not
restate it. What it answers is narrower: the source is somebody else's deck, so every token
value has to be read off it rather than chosen — and the three places you can read it from
each know something the other two do not.

Where the source came from changes nothing here. It is the same work whether the user handed
over a reference deck to design like, or asked for their own PPTX to be made editable
(`import-pptx`, which reads this guide for its `specs/art-direction.html`).

`themeHints` from `read_attachment` is not enough on its own: one background luminance, three
accent colours, two font families. It truncates the accents and cannot see a brand colour the
theme never declared.

## Three lenses on one source

**Lens B — the theme and the layouts, through `analyze_template`.** What the deck *declares*.
Call the MCP tool — not through `run_python` — on the source PPTX:

```
analyze_template(template="<path to the source .pptx>")
```

Inside an import the source is the immutable bundle's template, so the path is
`{bundlePath}/deck/template.pptx`, and the cloud needs `deck_id=` beside it.

It returns:

- `theme_colors` — up to ten resolved hex values, named `text`, `background`, `text2`,
  `background2` and `accent1`-`accent6`. The engine has already applied the master's colour
  map, so `background` is already the colour the source's master puts behind its slides and
  `text` the one it puts on top — whichever theme slots those turn out to be, and whether the
  deck is light or dark. This is the primary source for every `--color-*` token. Read every
  accent: the names map to whatever the source intends, and `themeHints.accentColors` stops at
  three.
- `fonts.halfwidth` / `fonts.fullwidth` — the theme's minor font, Latin and East Asian. Carry
  them through verbatim; no system-font substitution unless the source itself uses one. Either
  can come back empty, and no third (complex-script) family is reported.
- `slide_size` — `width`, `height` and `ptPerPx`. Every `NNpt` token derives through that
  factor.
- `layouts[]` — the layout *names*, each with its author's notes where the source carries
  any. Placeholder boxes are not in it. Ask for them one layout at a time with
  `analyze_template(template=…, layout="<name>")`, which adds `layout_detail.placeholders`:
  `idx`, `x`, `y`, `width`, `height`, a `description`, and `fontSize` where the layout sets
  one. `layout=` is on the local tool only — the cloud's `analyze_template` does not take it,
  so a cloud derivation reads margins and type sizes from Lens A instead.

**Lens A — the rendered slides, looked at.** What the deck *does*, and what each thing is for.
Lens C can tell you a hex is on 8% of the pixels; only looking tells you that it is a section
divider, or that the box has a soft shadow and a 12px radius. Needs rendered slides, so inside
an import it comes after the build; for a reference deck the user has not imported, import it
first or ask them for images.

Pick 4-6 slugs spanning the deck's variety: cover, a section header, a typical content slide,
one with a chart or table, the closing slide. How you get their PNGs differs by surface,
because only the cloud has a preview tool:

- **Cloud** — `get_preview(deck_id, slugs=["slide-001", "slide-003", "<a section-header
  slug>", "<a content slug with cards / lists>"], quality="high")`. Ask for `high` (1280px):
  line weights, corner radii and shadow softness are invisible at `low`.
- **Local** — there is no `get_preview`. The PNGs are a by-product of the build, already at
  1280px: pass the same slugs as `run_python(…, measure_slides=[…])`, and the result lists the
  absolute paths it wrote under `preview_files`. Open those.

Write down, per slide:

- **Background** — solid, gradient or bitmap; if solid, the rough hex (Lens C pins it down).
- **Title against body** — the same colour, or a separate accent? An accent used only in the
  title band?
- **Decoration motifs** — accent bars (length, weight, position), shadows (soft, hard,
  coloured), corner radii (sharp, rounded, pill), divider lines (1px, thicker, coloured), card
  backgrounds (filled, bordered, shadowed), bullet markers (round, square, arrow).
- **Layout grid** — left and right margin, title position, where body content starts, vertical
  rhythm. Cross-check against Lens B's `layout_detail.placeholders` for the layout the slide
  uses.
- **Typography hierarchy** — cover title against slide title against body: relative size,
  weight, italics, how much the font pair contrasts.

These are the only source for `--radius-*`, `--shadow-*`, `--border-*` and the decoration
tokens. Neither of the other lenses can produce them.

**Lens C — pixel frequency, through `analyze_template`'s `color_usage`.** What the deck
actually *spends its surface on*. Lens B says what is defined; a deck can define six accents
and use one.

No code of your own: the Lens B call already carries it. `color_usage` is up to 20
`{"color": "#RRGGBB", "percentage": n.n}` rows, descending, over the source's own rendered
slides, and it drops everything under 0.2%.

**It can come back `[]`.** The field is served from a cache keyed on the .pptx and its
modification time, and `analyze_template` only reads that cache — it never fills it. So an
empty `color_usage` is not a deck without colours and not something a second call fixes: it
means **Lens C is unavailable for this source**. Say so, and work from two lenses. Every token
the table below credits to Lens C falls to Lens A, and a value Lens A cannot see is left out
rather than guessed.

Reconciled against the other two:

- A percentage near `theme_colors.background` confirms the **real** background, which differs
  from `themeHints.backgroundLuminance` whenever the deck uses a non-default master.
- The deck's hero colour is the highest-percentage accent that is neither background nor text.
  It is rarely `accent1`.
- A high percentage matching nothing in `theme_colors` is a brand colour the theme never
  declared. Give it its own token, `--color-brand-<name>`, with Lens A saying what it is for.

## Which lens a token may come from

A token with no lens behind it does not go in `:root`. A guessed value is worse than a missing
one, because the composer then builds every slide on it.

| Token kind | Source |
|---|---|
| `--color-bg` | Lens B `theme_colors.background`, confirmed by a Lens C percentage. **Not** a guessed neutral, and not the scaffold's. |
| `--color-text` (required by `apply_style`) | Lens B `theme_colors.text` |
| `--accent`, `--accent-2` (one per accent in use) | Lens B `theme_colors.accent1..6`. The hero is Lens C's highest percentage, not necessarily `accent1`. |
| A brand colour outside the theme | Lens C outliers — high percentage, absent from `theme_colors`. `--color-brand-<name>`, its role from Lens A. |
| `--font-family` (the HTML's; the PPTX font comes from the template) | Lens B `fonts.halfwidth`, with `fonts.fullwidth` behind it for Japanese, verbatim |
| `--fs-cover-title` / `--fs-slide-title` / `--fs-body` (`NNpt`) | Lens B `layout_detail.placeholders` — a `fontSize` where the layout sets one, otherwise the text-frame `height` through `slide_size.ptPerPx`; cross-checked against Lens A's hierarchy |
| `--radius-*` / `--shadow-*` / `--border-*`, decoration motifs | Lens A only. Not seen, not declared. |
| Margin and grid (title position, body x/y) | Lens B `layout_detail.placeholders` `x` / `y` / `width` / `height`, one layout per call |

A value only one lens saw is still a value. Lens A gives meaning and Lens C only prevalence,
so a colour that sits on one slide and ranks twentieth by pixel count is encoded all the same
if Lens A saw it doing a job.

## What this does not decide

- **The style's parts, and that it is itself a deck built in the style.** The `style`
  workflow's skeleton, which `start_style()` hands you and which this guide does not summarise:
  a summary here would be one more thing to keep in step with it.
- **What goes on those slides.** Their own content, never the source deck's: no headline,
  bullet list, chart or figure of the source, and no placeholder copy standing in for one.
  The source's content lives in the deck's `slides/`, not in its style.
- **Where the file is written and how it is saved.** The `style` workflow, or `import-pptx`'s
  own step when this runs inside an import.
