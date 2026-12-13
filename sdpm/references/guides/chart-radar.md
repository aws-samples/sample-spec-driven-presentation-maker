---
description: "Read when a slide-JSON slide carries a radar chart — its data shape, setting the rings with yAxis, the outline's width and dash, and its markers. Which chart the data calls for, and its spoke and series limits, are in chart-choice; the fields every chart type shares are in slide-json-chart"
tags: [composer-pptx, translate]
---

Fields for `chartType: "radar"`. Whether a radar chart is what the data calls for, and how to
treat it so it stays readable, are in `chart-choice`; the fields every chart shares (series,
point overrides, data labels, markers, text, `style`) are in `slide-json-chart`.

## Data

`categories` are the spokes; each series carries one value per spoke in `values` and is drawn
as one closed outline.

```json
{"type": "chart", "chartType": "radar", "x": 460, "y": 216, "width": 1000, "height": 700,
 "categories": ["A", "B", "C", "D", "E"],
 "series": [{"name": "Series 1", "values": [4, 3, 5, 4, 2]}, {"name": "Series 2", "values": [2, 5, 3, 3, 4]}],
 "yAxis": {"min": 0, "max": 5, "majorUnit": 1}}
```

## Fields of its own

- `lineWidth` (pt, default 2.5) and `dashStyle` on the chart or a series set the outline.
- `marker` on the chart, a series or a point; `marker: {"shape": "none"}` for plain outlines.

## Axes

`xAxis` is the spokes and `yAxis` the rings: `yAxis` `min` / `max` / `majorUnit` set where the
rings fall, and `style.gridline*` draws them. A radar takes no axis titles, and on `xAxis` only
`tickMark` and `tickLabels.font`.

## Label positions

A radar takes no `dataLabels.position`.
