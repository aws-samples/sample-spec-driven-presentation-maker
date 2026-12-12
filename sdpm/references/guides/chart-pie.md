---
description: "Read when a slide-JSON slide carries a pie or donut chart — its data shape, its label defaults, slice colours, holeSize, the slice pulled out, the donut's centre text and the label positions it takes. Which chart the data calls for, the six-category limit and what belongs in a donut hole are in chart-choice; the fields every chart type shares are in slide-json-chart"
tags: [composer-pptx, translate]
---

Fields for `chartType: "pie"` and `"donut"`. Whether a pie is what the data calls for, and how
to treat it so it stays readable, are in `chart-choice`; the fields every chart shares (series,
point overrides, data labels, text, `style`) are in `slide-json-chart`.

## Data

One series: `categories` names the slices and `values` holds one value per slice.

```json
{"type": "chart", "chartType": "pie", "x": 300, "y": 216, "width": 1320, "height": 700,
 "categories": ["A", "B", "C"], "series": [{"name": "Series 1", "values": [50, 30, 20]}]}
```

## Fields of its own

- Slice colours are per point: `pointOverrides` on the series, each `{"color": "#RRGGBB"}` or
  `{"gradient": {...}}`. A slice without one takes the theme palette; the series `color` is
  not read.
- `explosion` in a slice's `pointOverrides` entry pulls that slice out, an integer 0–400 (% of
  the radius).
- Data labels show each slice's percentage by default (`content: ["percent"]`, format
  `"0%"`); `content: ["value"]` shows the amounts. `leaderLines` (pie only) draws a line to a
  label that sits away from its slice.
- A slice border (`line`, `lineWidth`, `dashStyle` on the series or a slice) defaults to the
  slide background, which draws the gaps between slices.
- Donut only: `holeSize`, the hole as a percentage of the diameter, an integer 10–90
  (default 50), and `centerLabel`, the text centred in the hole. What belongs in the hole is in
  `chart-choice`.

## Label positions

`dataLabels.position`: `center`, `insideEnd`, `outsideEnd`, `bestFit` on a pie; a donut takes
none.
