---
description: "Read when a slide-JSON slide carries a native chart — every field the chart types share (axes, series, point overrides, data labels, markers, text, borders, style), which field works on which type, the label positions each type takes, drawing what the fields do not name, and where the preview differs. The type's own fields are in its chart-* guide"
tags: [composer-pptx, translate]
---

# Slide JSON Chart

A `chart` element is a native PowerPoint chart, editable after the build. This guide holds
every field the chart types share; each type's guide (`chart-bar`, `chart-line`, `chart-pie`,
`chart-radar`, `chart-area`, `chart-scatter`) holds its data shape and its own fields, and
`chart-choice` holds which chart the data calls for. Colours, gridlines and fonts come from
the theme until a field sets them.

```json
{"type": "chart", "chartType": "bar", "x": 192, "y": 216, "width": 1536, "height": 700,
 "categories": ["A", "B", "C"], "series": [{"name": "Series 1", "values": [10, 20, 30]}]}
```

`chartType` is `bar`, `line`, `pie`, `donut`, `radar`, `area` or `scatter`; `stacked` and
`horizontal` make the bar variants and `stacked` the stacked area.

## The hierarchy

```
chart                    xAxis, yAxis, dataLabels, marker, lineWidth, dashStyle, centerLabel, style
└─ series[]              dataLabels, marker, lineWidth, dashStyle, color, opacity, line, legend
   └─ pointOverrides     "<index>": dataLabel, marker, color, gradient, opacity, line,
                         lineWidth, dashStyle, explosion
```

A lower level overrides a higher one. Objects (`marker`, `dataLabels`, `font`) merge key by
key: a chart `marker: {"size": 10}` and a series `marker: {"shape": "diamond"}` give a size-10
diamond. A plain value (`lineWidth`) replaces the one above it. The point level spells its
label `dataLabel`, singular.

## The axes

`xAxis` is the axis that runs across the chart and `yAxis` the one that runs up it, whatever
the type:

| Type | `xAxis` | `yAxis` |
|---|---|---|
| bar, stacked bar, line, area | categories | values |
| horizontal bar, stacked horizontal bar | **values** | **categories** |
| scatter | X values | Y values |
| radar | the spokes | the rings |
| pie, donut | none | none |

Axis fields:

- `title` — the axis title, `\n` for a line break. A `yAxis` title is written vertically
  (Japanese stacked top to bottom, other text turned 90°). Not on radar.
- `titleFont` — the title's text object (below).
- `min`, `max`, `majorUnit` — the scale, on a value axis only.
- `gridlines` — `true` / `false`; on by default on the value axis (`yAxis` on scatter).
  Radar takes it on `yAxis` only, where it draws the rings.
- `line: "none"` hides the axis line; `tickMark: "none"` hides the tick marks.
- `tickLabels` — the numbers or names along the axis:
  - `font` — their text object
  - `numberFormat` — an Excel format, on a value axis only (`"0%;0%"` shows negatives
    without the sign)
  - `rotation` — an integer −90–90 in degrees
  - `position` — `nextTo` (default), `low` (the low end of the axis, which puts the
    category names of a bar with negative values at the left), `high`, or `none`

```json
"yAxis": {"min": 0, "max": 100, "majorUnit": 20, "title": "Units",
          "tickLabels": {"numberFormat": "#,##0", "font": {"size": 12}}}
```

To hide an axis entirely, set `tickLabels.position: "none"` together with `line: "none"`,
`tickMark: "none"` and `gridlines: false`.

## The chart's own fields

- `title` — the chart title. `legend` — `true` / `false`; on by default, except that a
  single-series **bar** chart hides it unless `legend: true` says otherwise. Whether
  a chart wants a legend at all is in `chart-choice`.
- `dataLabels`, `marker`, `lineWidth`, `dashStyle` — the defaults for every series
  (below). `lineWidth` (pt, default 2.5) and `dashStyle` here reach the lines of line and
  radar only, never a border.
- `centerLabel` — the text in a donut's hole: a list of one to four lines, each
  `{"text": "...", "font": {...}}`, centred in the hole.

```json
"centerLabel": [{"text": "120", "font": {"size": 28, "bold": true}}, {"text": "Total"}]
```

## Series

- `name` — the legend entry. `values` — one number or `null` per category (`points` on
  scatter, in `chart-scatter`).
- `color` — `#RRGGBB`: the bar or area fill, the line and its markers. Without it the series
  takes the theme's accents in order. Pie and donut colour their slices per point instead.
- `opacity` — 0–1, the fill's opacity (the marker fill on line, radar and scatter); 0 is an
  invisible series.
- `line` — the border, as on a shape: `#RRGGBB` or `"none"`. On line and radar only
  `"none"`, which removes the line and leaves the markers.
- `lineWidth`, `dashStyle` — on line and radar the line itself; on bar, area, pie and donut
  the border. A border is drawn once any of `line`, `lineWidth`, `dashStyle` is written; the
  missing ones default to the series `color` (pie and donut: the slide background, which
  draws the gaps between slices), 1 pt and `solid`.
- `legend: false` — leaves this series out of the legend.
- `dataLabels`, `marker` — this series' labels and markers, merged over the chart's.

`dashStyle` (and `style.gridlineDash`) is one of `solid`, `dash`, `dot`, `dash_dot`,
`dash_dot_dot`, `long_dash`, `long_dash_dot`, `square_dot`.

```json
{"name": "Series 2", "values": [8, 14, 20], "lineWidth": 1.5, "dashStyle": "dash", "legend": false}
```

## Point overrides

`pointOverrides` on a series changes single points. The key is the point's 0-based position
in `values` (or `points`) as a string; the value takes:

- `color` — the bar or slice fill; on line, radar and scatter the point's marker.
- `gradient` — a fill in the form of a shape's `gradient` (`slide-json-elements`), on bar,
  pie and donut. It wins over `color`.
- `opacity`, and `line` / `lineWidth` / `dashStyle` for the border on bar, pie and donut.
- `marker` — merged over the series marker. `dataLabel` — this point's label, which also takes
  `text`.
- `explosion` — an integer 0–400, pulls a pie or donut slice out by that percentage of the
  radius.

```json
"pointOverrides": {"2": {"color": "#808080", "dataLabel": {"text": "Peak"}}}
```

## Data labels

`dataLabels` on the chart or a series, `dataLabel` on a point: `true` for the default
labels, `false` for none, or an object, which turns them on. Each level starts from the one
above it, so a point's `dataLabel` labels that point alone, and a point's `false` removes one
label from a labelled series.

- `content` — a list of `value`, `category`, `series` and, on pie and donut, `percent`.
  Default `["percent"]` on pie and donut, `["value"]` otherwise. On scatter `value` is the Y.
- `position` — where the label sits; each type's choices are in the table below.
- `numberFormat` — an Excel format (`"0%"`, `"#,##0"`, `"$#,##0"`). Without it the label
  follows the data, except `"0%"` when `content` has `percent` and not `value`. One format
  covers every value in the label. Its quoted text is written as is, while text you write
  (a point's `text`, titles, the centre label) gets a space between Japanese and Latin letters
  or digits; put that space inside the quotes to match (`"#,##0\" 億円\""`).
- `text` — the point level only: replaces that label's text, `\n` for a line break.
- `separator` — between the parts of `content` when it has two or more: `" "`, `"\n"`, up
  to 32 characters.
- `font` — the labels' text object.
- `fill`, `opacity`, `line`, `lineWidth`, `dashStyle` — a box behind the label, written as a
  shape's fill and line. A box border needs `line`.
- `leaderLines` — `true` / `false`, pie only, chart and series levels: the line PowerPoint
  draws to a label moved away from its slice.

```json
"dataLabels": {"content": ["category", "value"], "separator": "\n", "position": "outsideEnd",
               "numberFormat": "#,##0", "font": {"bold": true}}
```

## Markers

`marker` on the chart, a series or a point, on line, radar and scatter:

- `shape` — `circle` (default), `diamond`, `triangle`, `square`, `x`, `plus`, `star`,
  `dash`, `dot`, or `none` for no marker.
- `size` — an integer 2–72 in pt, default 8.
- `fill` — `#RRGGBB`, or `"none"` for a hollow marker. Default: the marker's border colour.
- `lineWidth` — the border's width in pt, default 1.5.

The border is the point `color`, else the series `color`. A point that writes only `color`
gets a border and fill in that colour; under a series `fill: "none"` it stays hollow.

```json
"marker": {"shape": "circle", "size": 10, "fill": "none", "lineWidth": 2}
```

## Text

Every text in a chart takes the same text object, `font`: `size` (pt), `color` (`#RRGGBB`),
`bold`, `italic`, `family`. `family` sets the half-width typeface; Japanese text uses the
`family` when it is a Japanese typeface and the deck's full-width font otherwise. Each key
falls back in the order given, then to the default:

| Text | Field | Falls back to | Default |
|---|---|---|---|
| Chart title | `style.titleFont` | `style.font` without its `size` | 14 pt bold, text colour |
| Axis title | `<axis>.titleFont` | `style.font` | 10 pt, text colour |
| Tick labels | `<axis>.tickLabels.font` | `style.font` | 10 pt, muted |
| Legend | `style.legendFont` | `style.font` | 10 pt, muted |
| Data labels | point `dataLabel.font` → series → chart `dataLabels.font` | `style.font` | 10 pt, text colour |
| Donut centre | `centerLabel[i].font` | `style.font` | 10 pt, text colour |

The text colour is the deck's; muted is halfway between it and the slide background; the
typeface is the deck's half-width font; `bold` defaults to `true` on the chart title and
`false` elsewhere, `italic` to `false`.

## The `style` object

The chart's surroundings, meant to be copied across a deck's charts unchanged. Twelve keys,
read for every chart type; a key a type has nothing for (gridlines on a pie) does nothing:

- `gridlineColor`, `gridlineWidth`, `gridlineDash` — the gridlines, the rings on a radar. A
  0.25 pt `dot` line reads as solid; a wider `gridlineWidth` shows the dots.
- `axisColor`, `axisWidth` — the axis lines.
- `font` — the default text object for every text in the chart: tick labels, legend, data
  labels, axis titles, the donut centre, and the title except for its `size`.
- `titleFont` — the chart `title` (default 14 pt).
- `legendFont` — the legend.
- `legendPosition` — `bottom` (default), `right`, `left`, `top`.
- `titlePosition` — `top` (default, centred) or `topLeft`.
- `chartArea`, `plotArea` — the chart's background and the plot area behind the data:
  `fill`, `opacity`, `line`, `lineWidth`, `dashStyle`, written as a shape's. A border needs
  `line`.

```json
"style": {"gridlineColor": "#D9D9D9", "gridlineWidth": 0.75, "gridlineDash": "dash",
          "axisColor": "#BFBFBF", "axisWidth": 0.75, "font": {"size": 12}, "titleFont": {"size": 16},
          "legendPosition": "bottom", "titlePosition": "topLeft", "plotArea": {"fill": "none"}}
```

## Which field works on which type

Bar is the clustered vertical bar, H-bar the horizontal one, Stacked and Stacked H the
stacked bars. ✓ works; — does nothing on that type, and lint reports it.

| Field | Bar | H-bar | Stacked | Stacked H | Line | Area | Pie | Donut | Radar | Scatter |
|---|---|---|---|---|---|---|---|---|---|---|
| `categories` | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | — |
| `stacked` | ✓ | ✓ | ✓ | ✓ | — | ✓ | — | — | — | — |
| `horizontal` `gapWidth` | ✓ | ✓ | ✓ | ✓ | — | — | — | — | — | — |
| `smooth` | — | — | — | — | ✓ | — | — | — | — | — |
| `holeSize` `centerLabel` | — | — | — | — | — | — | — | ✓ | — | — |
| `overlap` | ✓ | ✓ | — | — | — | — | — | — | — | — |
| `title` `legend` `style` `dataLabels` `series.dataLabels` `point.dataLabel` `series.pointOverrides` `series.opacity` `dataLabels.font` `dataLabels.separator` `dataLabels.fill` `dataLabels.opacity` `dataLabels.line` `dataLabels.lineWidth` `dataLabels.dashStyle` | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| `xAxis` `yAxis` `xAxis.tickMark` `yAxis.tickMark` `yAxis.gridlines` `yAxis.line` `xAxis.tickLabels.font` `yAxis.tickLabels.font` `yAxis.tickLabels.rotation` `yAxis.tickLabels.position` | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | — | — | ✓ | ✓ |
| `xAxis.title` `yAxis.title` `xAxis.titleFont` `yAxis.titleFont` `xAxis.gridlines` `xAxis.line` `xAxis.tickLabels.rotation` `xAxis.tickLabels.position` | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | — | — | — | ✓ |
| `xAxis.min` `xAxis.max` `xAxis.majorUnit` `xAxis.tickLabels.numberFormat` | — | ✓ | — | ✓ | — | — | — | — | — | ✓ |
| `yAxis.min` `yAxis.max` `yAxis.majorUnit` `yAxis.tickLabels.numberFormat` | ✓ | — | ✓ | — | ✓ | ✓ | — | — | ✓ | ✓ |
| `dataLabels.content.percent` `point.explosion` | — | — | — | — | — | — | ✓ | ✓ | — | — |
| `dataLabels.content.category` | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | — |
| `dataLabels.position` | ✓ | ✓ | ✓ | ✓ | ✓ | — | ✓ | — | — | ✓ |
| `dataLabels.leaderLines` | — | — | — | — | — | — | ✓ | — | — | — |
| `marker` `series.marker` `point.marker` `marker.lineWidth` | — | — | — | — | ✓ | — | — | — | ✓ | ✓ |
| `lineWidth` `dashStyle` | — | — | — | — | ✓ | — | — | — | ✓ | — |
| `series.color` `series.legend` | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | — | — | ✓ | ✓ |
| `series.line` | ✓ | ✓ | ✓ | ✓ | — | ✓ | ✓ | ✓ | — | — |
| `series.line.none` `series.lineWidth` `series.dashStyle` | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | — |
| `point.color` `point.opacity` | ✓ | ✓ | ✓ | ✓ | ✓ | — | ✓ | ✓ | ✓ | ✓ |
| `point.gradient` `point.line` `point.lineWidth` `point.dashStyle` | ✓ | ✓ | ✓ | ✓ | — | — | ✓ | ✓ | — | — |

`series.line` is a border colour; `series.line.none` is the value `"none"`. A `dataLabels.*`
row covers that key at the chart, series and point levels.

## Label positions by type

| Type | `position` takes |
|---|---|
| Bar, H-bar | `center`, `insideEnd`, `insideBase`, `outsideEnd` |
| Stacked, Stacked H | `center`, `insideEnd`, `insideBase` |
| Line, Scatter | `center`, `left`, `right`, `above`, `below` |
| Pie | `center`, `insideEnd`, `outsideEnd`, `bestFit` |
| Area, Donut, Radar | none |

## Drawing with the fields

Draw the chart natively and add by hand only what its fields cannot express, so the chart
stays editable and its numbers stay the data's.

- A representative point, such as a mean or a target, is its own one-point series with
  `legend: false`.
- To emphasise one bar or point, give it a colour and bold label through `pointOverrides`
  and leave the rest in one grey.
- In place of a legend, label each line at its last point with the series name, and show the
  latest value alone at its point; a long label there runs into the line.
- A forecast is a separate series that holds `null` up to where it starts, drawn with a
  `dashStyle`.
- A response band centred on its neutral segment is a stacked horizontal bar whose first
  series is an invisible filler (`opacity: 0`, `line: "none"`, `legend: false`,
  `dataLabels: false`), its values chosen so every bar's neutral segment is centred on the
  same position; hide the value axis.
- A waterfall, a Gantt chart and a funnel are stacked bars whose first series is the same
  invisible filler.
- A histogram is a bar chart with `gapWidth: 0`.
- Keep a label readable against what is behind it — the fill it sits on, or the chart
  background outside it — at a contrast ratio of at least 4.5:1 (3:1 at 18 pt, or 14 pt
  bold): dark text on a light fill, white on a dark one, a dark shade of the accent for
  coloured text on white.

## Where the preview differs from PowerPoint

The preview is drawn by LibreOffice, which differs from PowerPoint here:

- A `titlePosition: "topLeft"` title is drawn centred.
- Marker `opacity` is not drawn, and a hollow or differently filled marker is drawn filled in
  its border colour.
- A Japanese vertical axis title is drawn on its side.
- A point's marker on line, radar and scatter shows its shape and size but not its colour.
- On a horizontal bar, which legend entry PowerPoint drops for a series' `legend: false` is
  not yet confirmed to match the preview.
