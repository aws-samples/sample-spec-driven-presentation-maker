---
description: "Read when a slide-JSON slide uses an image treatment, a QR code, a code block, a native chart or video — and for the chart element and the fields every chart type shares, which are here rather than in the per-type guides. It locates the freeform element; the path contract itself is in freeform"
tags: [composer-pptx, translate]
---

# Slide JSON Media

Elements and image options beyond the common ones in `slide-json-elements`.

## image — treatments

Non-SVG images only.

```json
{
  "type": "image",
  "src": "profile.png",
  "x": 192, "y": 216, "width": 600, "height": 400,
  "mask": "circle|rounded_rectangle|hexagon|diamond|triangle|pentagon|star_5_point|heart|trapezoid",
  "maskAdjustments": [0.15],
  "crop": {"left": 10, "top": 5, "right": 10, "bottom": 5},
  "brightness": 20,
  "contrast": 10,
  "saturation": -100
}
```
- `mask`: clip image to a shape. For circular profile photos, decorative hexagons, etc. **Omit for screenshots and web images** — display them as plain rectangles by default.
- `maskAdjustments`: corner radius for rounded_rectangle, etc. (0–1)
- `crop`: trim the image (% per side, cutting inward)
- `brightness`: brightness adjustment (-100–100, 0=no change)
- `contrast`: contrast adjustment (-100–100, 0=no change)
- `saturation`: -100=monochrome (other values are not applied)
- `duotone`: two-color conversion `["#dark", "#light"]`. For brand-colored photo treatments
- shadow/glow/softEdge also apply to images (`slide-json-effects`)

## image — QR codes

`src: "qr:URL"`:

```json
{
  "type": "image",
  "src": "qr:https://example.com",
  "x": 1600, "y": 800, "width": 200, "height": 200,
  "color": "#FF9900",
  "gradient": {"angle": 0, "stops": [{"position": 0, "color": "#FF9900"}, {"position": 1, "color": "#FFFFFF"}]}
}
```
- Generates an SVG QR code with round dots, rounded finders, and transparent background
- `color`: dot color (omit for theme-aware default: dark→white, light→black)
- `gradient`: gradient specification (overrides `color`)
- `width`/`height`: default 200px

**QR code use cases**:
- Share URLs with the audience on the spot (demos, hands-on labs, docs)
- Improve survey/feedback form response rates
- Replace long URLs that would clutter the slide as text

## code blocks

Generate an include with the contract call:

```text
code_to_slide(deck_id="{deck_dir}", code="<source>", name="code",
              language="python", x=480, y=100, width=500, height=200)
```

It writes the file and returns `include_path`. Put **that** on the slide, verbatim:

```json
{
  "elements": [
    {"type": "include", "src": "includes/code.json"}
  ]
}
```

An `include`'s `src` is relative to the deck folder, so the bare file name names nothing and
the code block is simply absent from the built slide. `slide-json-elements` has the `include`
element itself.

The call takes `language` (python, typescript, go, java, yaml, json, …; default python),
`theme` (`dark` or `light`, default dark), and `x` / `y` / `width` / `height` in px. Nothing
else: the font size and the language label are not adjustable here.

Height includes the language label (22px). Code body height is `height - 22`.

## chart

Native PPTX chart (editable in PowerPoint).

```json
{
  "type": "chart",
  "chartType": "bar",
  "x": 192, "y": 216, "width": 1536, "height": 700,
  "categories": ["A", "B", "C"],
  "series": [{"name": "Series 1", "values": [10, 20, 30], "color": "#FF9900"}],
  "stacked": false,
  "horizontal": false,
  "legend": true,
  "dataLabels": false,
  "title": "Chart Title"
}
```

- `chartType`: `bar`, `line`, `pie`, `donut`, `radar`, `area`, `scatter`
- Colors, gridlines, and fonts are auto-adjusted from the theme
- `stacked`: bar and area variations. `horizontal`: bar only. `smooth`: line. `marker`: line, radar and scatter. `holeSize`: donut only.
  `scatter` takes `points: [[x, y], ...]` on each series in place of `categories` and `values`
- Which chart the data calls for, and the series and category limits past which one stops
  being readable, are in `chart-choice` — they hold for an HTML deck's charts too

### The `style` object, for every chart type

One `style` object on the element. These eight are read for every `chartType`, so an omission
in a per-type guide below means nothing: each lists only what is *its own*.

```json
"style": {
  "gridlineColor": "#E0E0E0", "gridlineWidth": 0.25, "gridlineDash": "dash",
  "axisColor": "#CCCCCC", "axisWidth": 0.75,
  "font": {"color": "#333333", "size": 10}, "titleFont": {"size": 14},
  "legendPosition": "bottom"
}
```

- `gridlineColor`, `gridlineWidth`, `gridlineDash` (`solid` / `dash` / `dot` / `dash_dot` /
  `dash_dot_dot` / `long_dash` / `long_dash_dot` / `square_dot`): the gridlines, the rings on a
  radar. Inert on pie and donut, which have none.
- `axisColor`, `axisWidth`: the axis lines. Inert on pie and donut.
- `font` — `size` (default 10), `color`: every text in the chart — tick labels, legend, data
  labels. Its `color` also reaches the title unless `titleFont` sets one.
- `titleFont` — `size` (default 14), `color`: the chart `title`.
- `legendPosition`: `bottom` (default) / `right` / `left` / `top`. A single-series **bar**
  chart hides its legend unless `legend: true` says otherwise; no other type does this. Whether
  a chart wants a legend at all is in `chart-choice`.

On the element rather than in `style`: `title`, read for every type, and `dataLabels`, read
for every type but scatter — `true` for the default labels, or an object with `content` (a list of `value`,
`category`, `series`, and `percent` on pie and donut) and `numberFormat`, the label format:
`"0%"` for a share, `"#,##0"` or `"$#,##0"` for an amount.

Type-specific fields — `gapWidth` and `overlap` on bar, `lineWidth` on line and radar,
`marker` (`shape: "none"`, `size`) on line, radar and scatter — are in that type's guide, and
are read only for those types.

- For variations, axis control and the type-specific fields, read the relevant guide:
  - `read_guides(["chart-bar"])` — bar/column charts
  - `read_guides(["chart-line"])` — line/trend charts
  - `read_guides(["chart-pie"])` — pie/donut charts
  - `read_guides(["chart-radar"])` — radar/spider charts
  - `read_guides(["chart-area"])` — area/stacked area charts
  - `read_guides(["chart-scatter"])` — XY scatter charts

## freeform
```json
{
  "type": "freeform",
  "x": 192, "y": 216, "width": 576, "height": 162,
  "fill": "none",
  "line": "#FFFFFF",
  "lineWidth": 3,
  "path": [
    {"cmd": "M", "x": 0, "y": 162},
    {"cmd": "C", "pts": [[100, 162], [100, 80], [200, 80]]},
    {"cmd": "L", "x": 576, "y": 0},
    {"cmd": "Z"}
  ]
}
```

A shape whose outline you write yourself, for a curve or a profile no preset gives you.

`read_guides(["freeform"])` before you write one: the coordinate system, the command set, the
control points, multiple paths and fill mode, the arrow heads, the text inside, and what the
shape supports of the usual fill, line and effect fields are all there, and the example above
is not enough to write a second one from.

## video

```json
{
  "type": "video",
  "src": "demo.mp4",
  "poster": "demo-poster.png",
  "x": 100, "y": 200, "width": 800, "height": 450
}
```

- `src`: video file path (mp4, avi, wmv, mov)
- `poster`: poster frame image (optional)
