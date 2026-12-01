---
description: "Slide HTML format — slides/<slug>.html sections, data-ph / data-region, tokens, deck.css, notes, images, chrome; slide scripts are in slide-html-scripts"
tags: [composer-html]
---

# Slide HTML Reference

An HTML deck (`deck.json` `"outputFormat": "html"`) is the same deck directory as a PPTX
deck, with slides written as HTML. After each change `run_python` assembles every slide into
one self-contained `output.html` (reveal.js, offline), checks the changed slides and returns
the findings as warnings, each naming its fix.

```
<deck>/
├─ deck.json            template, defaultBackground, outputFormat "html"
├─ deck.css             shared component classes (written by the layout pass)
├─ specs/               brief.md, art-direction.html, outline.md
├─ slides/<slug>.html   one <section> per file
└─ output.html          generated — open it in a browser
```

The `deck.json` fields are in the `deck-json-spec` guide.

## What a slide can use

A slide is a web page: HTML, CSS and JS within this range.

- Any layout, styling, inline SVG, CSS transitions and animations.
- Slide scripts that run while presenting and respond to the presenter's clicks, keys, pointer
  and inputs, with the bundled Apache ECharts 6.1.0 and D3 7.9.0 (the `slide-html-scripts` guide).
- Steps within a slide: `class="fragment"` reveals an element on the next step (effect
  classes such as `fade-up`; `data-fragment-index="N"` orders or groups steps).
- Motion across a prefix group (`demo-1`, `demo-2`): `data-auto-animate` on both sections and
  the same `data-id` on each element that carries over; each slide of the group is complete
  on its own.
- Everything offline: data lives in the slide's script or markup, images in the deck.
  Links (`<a href>`) open in a new tab.

## File contract

Each `slides/<slug>.html` holds exactly one `<section>`, with `data-layout` naming a layout of
the template. Slide order comes from `specs/outline.md`; the assembler sets `data-slug`.

```html
<section data-layout="Title Only" data-libs="d3">
  <h1 data-ph="title">Claim headline</h1>
  <div data-region="body" style="left:96px;top:210px;width:1728px;height:640px">
    <p class="lead" style="font-size:calc(var(--fs-body) * var(--sdpm-pt-scale))">…</p>
    <svg class="figure" width="1728" height="520"></svg>
  </div>
  <style>.lead { color: var(--color-text); }</style>
  <script>
    var accent = getComputedStyle(section).getPropertyValue('--sdpm-theme-accent1').trim();
    var figure = d3.select(section.querySelector('.figure'));
    var animate = !Reveal.isPrintView();  // the PDF and the PNG show the final state
    // draw into figure with accent; transition only when animate
  </script>
  <aside class="notes">Speaker notes</aside>
</section>
```

## Canvas

The section is the template's slide size in px (`template_html.slideSize.width` × `height`,
1920 × 1080 for a 16:9 template). `data-ph` elements are positioned by the template and
`data-region` boxes are absolute; give any other positioned element `position:absolute`
yourself. Flex and grid work inside. The template ground and decorations are the section
background.

## `template_html`

`start_composing(..., mode="html")` returns the template's description:

| Field | Meaning |
|---|---|
| `slideSize` | `{width, height, ptPerPx}` — canvas px and points per px |
| `ptScale` | `0.75 / ptPerPx` — the value of `--sdpm-pt-scale` |
| `fonts` | `{major, minor, halfwidth, fullwidth}` |
| `themeColors` | `text`, `background`, `text2`, `background2`, `accent1`…`accent6` (hex) |
| `ground` | master background colour, or null |
| `layouts[].name` | the `data-layout` value (template order) |
| `layouts[].curated`, `notes` | whether the template recommends the layout, and its usage note |
| `layouts[].placeholders[]` | `{key, type, bbox{x,y,w,h}, text, aliases?, prompt?}` — `key` is the `data-ph` value; `aliases` adds `title` / `subtitle`; `text` is the resolved text style |
| `layouts[].chrome` | `slideNumber` / `footer` boxes the deck draws (see Chrome) |
| `layouts[].decorations[]` | `{name, source, bbox, kind}` — `ground` (covers most of the canvas), `band` (backs a placeholder, e.g. a title band) or `obstacle` (logo, copyright, mark) |
| `layouts[].ground` | `{kind: "solid", color}` or `{kind: "baked"}` (picture / gradient ground) |

## Placeholders — `data-ph`

`data-ph="<key>"` puts an element where the layout's placeholder is and styles it like the
template (font, size, colour, alignment, bullets per list level); `title` and `subtitle` work
as aliases. Override the element's own properties with an inline `style`, a slide `<style>`
rule or a `deck.css` class. For its paragraphs and list items, use a slide `<style>` rule that
names the placeholder, `[data-ph="body"] li { … }`, which outranks the template's own rules.
A placeholder left out draws nothing.

## Regions — `data-region`

`data-region="<name>"` marks a content area the layout pass decided: a box with absolute px
(`left`, `top`, `width`, `height` in its `style`) and a short identifier as its name. Content
composers fill it and keep its coordinates.

## Styles

- **Slide `<style>`** — any number inside the section, nested under that slide automatically
  (`section[data-slug="<slug>"] { … }`), so plain selectors are local to it; `&` is the
  section itself (`&{…}`, `&.dark{…}`). Keyframe names are made per slide, so two slides
  may both use `pulse`; `@font-face` and `@property` stay global.
- **Inline `style`** — positions and one-off tweaks.
- **Font sizes** — `calc(var(--fs-x) * var(--sdpm-pt-scale))` with an `--fs-*` token of
  `specs/art-direction.html`. Tokens are points; `--sdpm-pt-scale` turns them into canvas px,
  so one token prints at the same size on any template.
- **Colours** — the style's `:root` tokens (`var(--color-…)`) and the template's
  `var(--sdpm-theme-<role>)`.
- **Fonts** — the style's `--font-family`, with the template's fonts as fallback.

## `deck.css`

`<deck>/deck.css` holds what the whole deck shares: the component classes of the style's
`Component:` and `Pattern:` parts (card, takeaway, table, step…), sized with `--fs-*` tokens
and coloured from `:root` tokens. The layout pass writes it; content composers use its classes
and put one-slide rules in the slide's `<style>`. It is embedded once, unscoped, after the
style and template CSS and before the slide styles, so a change re-renders every slide.

## Icons and images

- Icons: `search_assets` → `<img src="assets:<source>/<name>">`. SVG icons are inlined; `alt`
  becomes the accessible label. Each icon contrasts with the background it sits on: choose the
  variant with `search_assets` `theme_filter`, or set the inlined SVG's colour with CSS `fill`
  (icon packs without light and dark variants draw in black by default).
- Images: paths relative to the deck root (`images/photo.png`) or `attachments/…`, in `src`,
  `srcset`, `poster`, SVG `<image href>` and CSS `url(…)` / `image-set(…)`; each is embedded
  as a data URI. A deck SVG file stays an image; to style or animate an SVG, write the `<svg>`
  in the slide.

## Chrome — page numbers and footers

On every slide whose layout has `chrome` boxes, the deck draws the slide number (and a footer
when the template has literal footer text), marked `data-sdpm-chrome`.

## Where a line breaks

The browser decides, from the text and from `<html lang>`. The build writes that attribute
from `deck.json`'s `language`, so a deck that declares `ja` gets the browser's East-Asian
line breaking and a deck that declares nothing gets its defaults.

- Nothing in the deck turns wrapping off. A box is sized by `deck.css` and the style's
  tokens; text that does not fit wraps, and if it still does not fit the slide overflows.
- A `<br>` you write is tied to the font size and the box width it was written for. Change
  either and it lands somewhere else, so measure a slide you have broken by hand
  (`measure_slides`) and read where the lines actually end. The browser check reads the
  rendered page, so it sees the break you got rather than the one you meant.

## Notes and viewing

Speaker notes go in `<aside class="notes">` inside the section. The slide itself carries only
what the audience reads: every visible text, captions, labels and the starting text of a field
that a control fills included, names the content. How the presenter operates the slide is
written only in the notes. **How to write them** is the `speaker-notes` guide:
`read_guides(["speaker-notes"])`. Open
`<deck>/output.html` in a
browser: arrow keys step through slides and fragments, `S` opens the speaker view with the
notes, and `output.html?print-pdf` prints to PDF.
