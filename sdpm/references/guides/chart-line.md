---
description: "Read when a slide-JSON slide carries a line or trend chart — its data shape, smooth, the line's width and dash, its markers, and the label positions it takes. Which chart the data calls for is in chart-choice; the fields every chart type shares are in slide-json-chart"
tags: [composer-pptx, translate]
---

Fields for `chartType: "line"`. Whether a line chart is what the data calls for, and how to
treat it so it stays readable, are in `chart-choice`; the fields every chart shares (axes,
series, point overrides, data labels, markers, text, `style`) are in `slide-json-chart`.

## Data

`categories` are the points along the line, in order; each series carries one value per
category in `values`, and a `null` leaves a gap. Each series is one line in its `color`, with
a circle marker at every point.

```json
{"type": "chart", "chartType": "line", "x": 192, "y": 216, "width": 1536, "height": 700,
 "categories": ["A", "B", "C", "D"],
 "series": [{"name": "Series 1", "values": [10, 14, 12, 18]}, {"name": "Series 2", "values": [6, 9, 11, 10]}]}
```

## Fields of its own

- `smooth: true` curves the line between points.
- `lineWidth` (pt, default 2.5) and `dashStyle` on the chart or a series set the line itself.
  `line: "none"` on a series removes the line and keeps its markers.
- `marker` on the chart, a series or a point; `marker: {"shape": "none"}` for a plain line.

## Axes

`yAxis` is the value axis; `xAxis` runs along the categories.

## Label positions

`dataLabels.position`: `center`, `left`, `right`, `above`, `below`.
