---
description: "Read while composing or revising a slide's visual treatment — choosing theme-compatible colours, a readable type hierarchy, effects, gradients, whitespace, table treatment and vertical balance, with the contrast ratios and minimum sizes"
tags: [composer, style]
---

# Design Rules

Everything here is a preference, and the applied style outranks it: where a style's rules say
otherwise, follow the style. Nothing here says how a slide is written —
the fields, the units and the limits the build enforces are the format's (`slide-json-spec` for
slide JSON, `slide-html-spec` for HTML).

## Color

Theme colors are the foundation: the style's `:root` tokens, and for a PPTX template the theme
`analyze_template` reports. Use them as the base, extending with accent or emphasis colors as
needed. Colors that clash with the theme break the template's visual coherence.

The more colors you use, the more scattered the viewer's attention becomes. Fewer accent colors mean stronger emphasis.
Too few colors, however, make it hard to distinguish different pieces of information.
Keep the number of colors beyond background and text to the minimum needed to differentiate your content.

Contrast ratios follow WCAG: 4.5:1 for normal text, 3:1 for large text (18pt+).
Dark background → white text. Light background → black text.
Theme detection: if the background color from analyze_template has low brightness, it's dark (white text); high brightness means light (black text).
Don't rely on color alone to convey information — consider color vision diversity.

**Constraints:**
- Default to no emoji in slide text, unless the style says otherwise. The built file keeps the
  character, but the host that renders your preview may carry no emoji face — the remote image
  installs Noto Sans and Noto Sans CJK and no emoji font — so it draws as a blank box in the
  one image you check the slide against. `search_assets(queries=["…"], kind_filter="icon")`
  gives an icon that renders everywhere

## Typography

Size differences create content hierarchy. When headings and body text are the same size, structure becomes unreadable.
Too much difference and the body text becomes too small to read.
Choose size gaps that convey hierarchy, adapting to the slide's information density and layout.

Minimum sizes: body text 14pt+, headings 20pt+. Below these, readability drops on projected screens.

Those are the sizes a person reads, not the numbers you type: how a point size reaches the
slide is the format's, and the two formats do it differently. Follow the font-size contract in
the format guide for the deck you are building.

## Icons

When, how and at what size to use icons: the `visual-forms` guide.

## Effects

The essence of effects is visual weighting. A shadow makes an element appear to float, creating separation from its surroundings.
The more effects an element has, the more it demands attention. When too many elements demand attention, none stand out.

- Shadow: lifts elements off the background. The staple for card layouts. Subtle shadows are invisible on dark backgrounds
- Glow: luminous feel. Shines on dark backgrounds. Nearly invisible on light backgrounds
- 3D Rotation: depth and motion. Suited for screenshots and mockups. Hurts readability when applied to text
- Reflection: premium feel. Suited for product images. A subtle size is enough
- Soft Edge: blurs boundaries to blend into the background. Suited for photos
- Bevel: dimensionality. Feels out of place when flat design is the baseline

Stacking effects adds richness but also noise.
If there's no reason to make an element stand out, it doesn't need effects.

## Gradients

Express change or directionality. Similar or adjacent hues produce natural-looking gradients.
Overuse leads to decorative excess, where appearance overshadows content.

## Variation

Repeating the same frame, card, or layout makes the presentation monotonous.
When the audience gets used to a repeating structure, they start skimming the content.
Vary the expression even for the same information structure — cards → lists, horizontal → vertical, framed → frameless.
Too much variation, however, breaks visual consistency.

## Whitespace

Whitespace isn't emptiness — it's where the eye rests.
Packing elements too tightly makes the slide feel cramped, leaving the viewer unsure where to look.
Too much whitespace makes the slide feel sparse and lacking in substance.
Let the distance between elements reflect their relationship — related items close together, independent items further apart.

## Tables

A table is read cell by cell, so its treatment decides whether anyone finishes it.

- Fewer rows means more padding, not a smaller table. A four-row table with tight rows wastes
  the slide; scale the padding up until the table fills the space it was given.
- Horizontal rules only read cleaner than a full grid. The vertical lines are usually doing
  nothing that the column gap does not already do.
- An accent on one column is how the recommended option gets chosen. It is also the whole
  budget: two accented columns compare nothing.
- Hiding the column structure — merged rows, no borders — makes a table look like three
  columns while it is six. Use it to show one value across a span and reveal the sub-columns
  only where they matter.
- Mixing sizes inside a cell is how a figure carries its unit: the number large and coloured,
  the unit small and neutral.

The fields that do this are the format's: `table` for slide JSON, HTML and CSS for an HTML deck.

## Layout Balance

Balance elements vertically within the content area. Do not cluster at the top unless
intentional (e.g. hero title), and aim to reach the bottom of the content area rather than
leaving a band of empty slide under the last element.

Where that area is, and in what units, is the format's: the drawing area in `slide-json-spec`
(and `grid`, which computes regions inside it from the template's own placeholders) for slide
JSON; `deck.css` and the style's tokens for an HTML deck.

Common block sizes, as a starting point rather than a rule: a card 400–600px wide, a column
about 900px in a two-column split. Anything much narrower stops holding a sentence.
