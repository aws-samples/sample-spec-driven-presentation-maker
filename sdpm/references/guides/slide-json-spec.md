---
description: "Slide JSON format core — deck folder, slides/*.json, comments, notes, placeholders, coordinates, styled text, and the guide holding each element's fields"
tags: [composer-pptx, translate]
---

# JSON Schema Reference

The core of the slide format. **Elements** at the end names the guide that holds each element
type's fields, the effects and the visual-form recipes.

## Deck Structure

A deck is a directory with the following structure:

```
my-presentation/
├── deck.json              ← metadata (template, fonts, defaultTextColor)
├── slides/                ← one JSON file per slide
│   ├── intro.json
│   ├── problem.json
│   └── solution.json
└── specs/
    ├── outline.md         ← slide order (slug list)
    ├── brief.md
    └── art-direction.html
```

### deck.json

Deck metadata only; the slides live in `slides/`. Its fields are in the `deck-json-spec` guide.
An element's `fontColor` / `iconColor` takes precedence over the deck's `defaultTextColor`.

### slides/{slug}.json

Each slide is a separate file. The filename (without `.json`) is the slug.

```json
{
  "layout": "Title Only with Left Line",
  "placeholders": {"0": "Introduction"},
  "notes": "Welcome everyone...",
  "elements": [...]
}
```

Slide order is `specs/outline.md` (one `- [slug] …` line per slide); `generate_pptx` builds the
deck directory in that order.

## Comments

JSON has no comment syntax, so use the `_comment` key. An entry with no `type` is
comment-only and produces nothing (a section marker). On an element that has a `type`,
`_comment` is an ignored annotation — the element is built as usual.

```json
{"_comment": "--- Section: Problem ---"}
```

## Slide Background

```json
{
  "layout": "blank",
  "background": "#232F3E",
  "defaultTextColor": "#FFFFFF",
  "elements": [...]
}
```

- `"background"`: Solid fill color for the slide background. Overrides the deck's `defaultBackground` (or the template background) for this slide only.
- `"defaultTextColor"`: Override the deck.json `defaultTextColor` for this slide. Affects text, icons, lines, and table auto-colors.
- Omit either to use the deck.json / template default.
- When `background` is set, table auto-colors and icon theme (dark/light) also adapt automatically.
- Per-element `fontColor` / `iconColor` still takes highest priority.

## Animations and Transitions

A slide may carry `transition` and `animations`; `deck.json` carries only the
`animations.enabled` / `transitions.enabled` switches; elements carry `id` and `morphId` as
targets. Write none of it from this section — the contracts are
`read_guides(["animations"])` for object animations (sequences, presets, triggers, timing,
builds) and `read_guides(["transitions"])` for slide transitions (effect option sets, Morph,
`morphId`). A slide must still say everything with motion off.

## notes and elements

A slide has two layers: `notes` is what the presenter says, `elements` is what is drawn. Both
are optional to the build, and their order in the file has no meaning to it. Which to settle
first is a way of working rather than a format rule, so it is not this guide's: `speaker-notes`
carries one method and says you may disagree with it.

`notes` is a plain string: `{{attr:...}}` styling is stripped for the presenter, and a
hyperlink keeps its text and its URL. Where the build puts it — inside the .pptx or beside
the deck — is a `deck.json` field (`deck-json-spec`). **How to write it** is the
`speaker-notes` guide: `read_guides(["speaker-notes"])`.

## Where a line breaks

The build sets a run's language to `ja-JP` when the line contains CJK characters, because
PowerPoint's East-Asian line breaking — kinsoku, trailing-punctuation compression — keys off
the run language. So a Japanese line does not wrap mid-sentence and you do not arrange that
yourself. What you decide is how much goes in a line and where your own breaks go.

- `\n` in a text value is an explicit break. The automatic wrap can fall inside a word; a
  long Latin word is never broken, so one in a narrow box leaves the line ends ragged.
- A break you typed is tied to the font size and the box width it was typed for. Change
  either and it lands somewhere else, so measure a slide you have broken by hand
  (`measure_slides`) and read where the lines actually end.
- `autoWidth: true` turns wrapping off entirely: the box grows instead. `wrap: "none"` does
  the same for a textbox.

## Slide Layouts

Use the template's actual layout names. Check with `analyze_template(template)`.

Specify `"0": ""` in placeholders to delete the title placeholder.

## Placeholders

All placeholder content is specified via the `placeholders` dict, keyed by placeholder index (as string).
Each layout in `analyze_template(template)` lists its placeholders: the index, position, size and description of each.

```json
"placeholders": {
  "0": "Text",
  "1": "Subtitle text",
  "11": {
    "text": "{{bold:AWS}} Service Overview",
    "fontSize": 36,
    "fontColor": "#FF9900",
    "bold": true,
    "italic": true,
    "align": "center"
  }
}
```

- String form: simple text
- Object form: only `text` is required, everything else is optional
- Styled Text (`{{bold:...}}`, `{{#RRGGBB:...}}`, etc.) works in both forms
- `"0": ""` / `"0": {"text": ""}` deletes the placeholder

**Use cases**:
- Long title → reduce `"fontSize"` to fit
- Emphasize a keyword → `"text": "{{#FF9900:AWS}} Service Overview"` for partial color
- Full canvas → `"0": ""` to remove the title
- Title overlaps subtitle → `"offsetY": -10` to shift up, `"offsetHeight": 30` to expand height

**Position offsets** (relative to layout default, in px):
- `offsetX`: X offset (positive=right, negative=left)
- `offsetY`: Y offset (positive=down, negative=up)
- `offsetWidth`: width offset (positive=wider, negative=narrower)
- `offsetHeight`: height offset (positive=taller, negative=shorter)

```json
"placeholders": {
  "0": {
    "text": "A Long Title Text",
    "fontSize": 28,
    "offsetY": -10,
    "offsetHeight": 30
  }
}
```

## Positioning

- Coordinates and sizes are in pixels (px)
- Canvas width is always 1920px. Height depends on the template's aspect ratio
  (check `deck.json` `slideSize` or `analyze_template(template)` `slide_size`)
- Drawing area the template leaves: x=58–1862, y = title bottom + margin to H−130
  (H = slide height from slideSize; for 16:9 H=1080 → y=173–950). `grid` computes regions
  inside it; how much of it a slide should fill is `design-rules`

### Coordinate quick reference (16:9 example, H=1080)

| % | x (horizontal) | y (vertical, 16:9) |
|---|----------------|---------------------|
| 5 | 96 | 54 |
| 10 | 192 | 108 |
| 25 | 480 | 270 |
| 50 | 960 | 540 |
| 75 | 1440 | 810 |
| 100 | 1920 | 1080 |

For other aspect ratios, y values scale with H (e.g. 4:3 H=1440: 100% y=1440).

Block sizes that fit those columns, and how full a slide should be, are preferences —
`design-rules`. Icon size is relative to context — `visual-forms`.

## Styled Text

```
{{bold:Bold text}}
{{italic:Italic text}}
{{#FF9900:Orange text}}
{{24pt:24 point text}}
{{bold,24pt,#FF9900:Combined styles}}
{{font=Lucida Console:Code font}}
{{eafont=Noto Serif JP:CJK font}}
{{link:https://example.com:Link text}}
```

> NOTE: `font=` sets Latin letters and digits. CJK text follows it only when the font is a CJK
> family (Meiryo, Noto Sans JP, …) and otherwise keeps the deck's `fonts.fullwidth`; `eafont=`
> names the CJK font outright.

> NOTE: Combine styles with commas (`{{bold,#FF0000:x}}`), not by nesting.
> Nested tags (`{{bold:{{#FF0000:x}}}}`) are tolerated by the engine — they
> are normalized to the comma form with inner attributes taking priority —
> but the comma form is the canonical syntax. Nesting `link` is not supported.
>
> A tag ends at the first `}}`: write a `}` inside one as `\}` (`\\}` in slide JSON).

## Elements

`elements` is an array drawn in order, later elements on top; positions and sizes are px.
Each element type's fields are in a guide that `read_guides` returns:

- `slide-json-elements` — `textbox`, `shape`, `line`, `image` (icons, pictures), `include`,
  `group`, and `override` (a slide that inherits another slide's elements)
- `slide-json-media` — image masks, crops and colour treatments, QR codes, code blocks
  (`code_to_slide`), `freeform`, `video`
- `slide-json-chart` — `chart`: the fields every chart type shares
- `slide-json-effects` — shadow, glow, soft edge, reflection, bevel and 3D rotation on shapes,
  textboxes and images
- `table`, `chart-bar` / `chart-line` / `chart-pie` / `chart-radar` / `chart-area` / `chart-scatter`, `freeform` — the full references of those
  elements

What to draw out of those elements is a separate question, and not every reader of this guide
gets to decide it: `visual-forms` holds when a form is worth drawing, icon use and sizes, and
the geometry of flow, cycle, hub, hierarchy, matrix, timeline, progress and the rest. A
composer is handed it. A translator is not — a translation repairs the fields above and
changes no visual treatment.
