---
description: "Read when a style must be derived from an existing PPTX — how to read the source's real tokens from its theme XML, its rendered slides and their pixel frequencies, and which of the three a given token may come from"
tags: [style, orchestrator]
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

- `theme_colors` — the canonical 12 slots (`lt1`, `dk1`, `accent1`-`accent6`, `hlink`,
  `folHlink`). The primary source for every `--color-*` token. Read every accent: the names
  map to whatever the source intends, and `themeHints.accentColors` stops at three.
- `fonts.latin` / `fonts.eastAsian` / `fonts.complex` — carry them through verbatim. No
  system-font substitution unless the source itself uses one.
- `layouts[]` — placeholder positions per layout: where the title sits, where body content
  starts, how wide it runs.

**Lens A — the rendered slides, looked at.** What the deck *does*, and what each thing is for.
Lens C can tell you a hex is on 8% of the pixels; only looking tells you that it is a section
divider, or that the box has a soft shadow and a 12px radius. Needs rendered slides, so inside
an import it comes after the build; for a reference deck the user has not imported, import it
first or ask them for images.

```
get_preview(deck_id, slugs=["slide-001", "slide-003", "slide-005",
                            "<a section-header slug>",
                            "<a content slug with cards / lists>"],
            quality="high")
```

Pick 4-6 slugs spanning the deck's variety: cover, a section header, a typical content slide,
one with a chart or table, the closing slide. `quality="high"` (1280px) earns its tokens here,
because line weights, corner radii and shadow softness are invisible at low quality.

Write down, per slide:

- **Background** — solid, gradient or bitmap; if solid, the rough hex (Lens C pins it down).
- **Title against body** — the same colour, or a separate accent? An accent used only in the
  title band?
- **Decoration motifs** — accent bars (length, weight, position), shadows (soft, hard,
  coloured), corner radii (sharp, rounded, pill), divider lines (1px, thicker, coloured), card
  backgrounds (filled, bordered, shadowed), bullet markers (round, square, arrow).
- **Layout grid** — left and right margin, title position, where body content starts, vertical
  rhythm. Cross-check against Lens B's `layouts[]`.
- **Typography hierarchy** — cover title against slide title against body: relative size,
  weight, italics, how much the font pair contrasts.

These are the only source for `--radius-*`, `--shadow-*`, `--border-*` and the decoration
tokens. Neither of the other lenses can produce them.

**Lens C — pixel frequency, through PIL.** What the deck actually *spends its surface on*.
Lens B says what is defined; a deck can define six accents and use one. Run it over the same
rendered PNGs Lens A looked at:

```python
from collections import Counter
from PIL import Image
import os

preview_files = sorted(p for p in os.listdir("previews") if p.endswith(".png"))
sample = preview_files[:6]  # cover + a few content slides
pixel_counts = Counter()
for f in sample:
    img = Image.open(os.path.join("previews", f)).convert("RGB").resize((150, 150))
    for count, rgb in img.getcolors(maxcolors=150 * 150):
        pixel_counts[rgb] += count
common = pixel_counts.most_common(20)
swatches = ["#{:02X}{:02X}{:02X}".format(r, g, b) for (r, g, b), _ in common]
print("Top 20 hex by pixel frequency:", swatches)
```

Reconciled against the other two:

- A frequency near `lt1` or `dk1` confirms the **real** background, which differs from
  `themeHints.backgroundLuminance` whenever the deck uses a non-default master.
- The deck's hero colour is the most frequent accent that is neither background nor text. It
  is rarely `accent1`.
- A high frequency matching nothing in `theme_colors` is a brand colour the theme never
  declared. Give it its own token, `--color-brand-<name>`, with Lens A saying what it is for.

## Which lens a token may come from

A token with no lens behind it does not go in `:root`. A guessed value is worse than a missing
one, because the composer then builds every slide on it.

| Token kind | Source |
|---|---|
| `--color-bg` | Lens B `theme_colors.lt1` (light deck) or `dk1` (dark deck), confirmed by Lens C frequency. **Not** a guessed neutral, and not the scaffold's. |
| `--color-text` (required by `apply_style`) | Lens B `theme_colors.dk1` (light deck) or `lt1` (dark deck) |
| `--accent`, `--accent-2` (one per accent in use) | Lens B `theme_colors.accent1..6`. The hero is Lens C's most-used, not necessarily `accent1`. |
| A brand colour outside the theme | Lens C outliers — high frequency, absent from `theme_colors`. `--color-brand-<name>`, its role from Lens A. |
| `--font-family` (the HTML's; the PPTX font comes from the template) | Lens B `fonts.latin / eastAsian / complex`, verbatim |
| `--fs-cover-title` / `--fs-slide-title` / `--fs-body` (`NNpt`) | Lens B `layouts[]` text-frame heights, derived to pt; cross-checked against Lens A's hierarchy |
| `--radius-*` / `--shadow-*` / `--border-*`, decoration motifs | Lens A only. Not seen, not declared. |
| Margin and grid (title position, body x/y) | Lens B `layouts[]` placeholder x/y/width/height |

A value only one lens saw is still a value. Lens A gives meaning and Lens C only prevalence,
so a colour that sits on one slide and ranks twentieth by pixel count is encoded all the same
if Lens A saw it doing a job.

## What this does not decide

- **The style's parts, and that it is itself a deck built in the style.** The `style`
  workflow's skeleton: cover, rules, message grammar, one slide per pattern, closing. Nothing
  in a style is a specimen sheet — the palette is seen on the slides, the type ramp is the
  slides' own titles and body.
- **What goes on those slides.** Their own content, never the source deck's: no headline,
  bullet list, chart or figure of the source, and no placeholder copy standing in for one.
  The source's content lives in the deck's `slides/`, not in its style.
- **Where the file is written and how it is saved.** The `style` workflow, or `import-pptx`'s
  own step when this runs inside an import.
