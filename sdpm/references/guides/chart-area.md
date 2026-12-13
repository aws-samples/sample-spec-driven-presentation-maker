---
description: "Read when a slide-JSON slide carries an area or stacked-area chart — its data shape, stacking and its axes. Which chart the data calls for, and where one stops being readable, are in chart-choice; the fields every chart type shares are in slide-json-chart"
tags: [composer-pptx, translate]
---

Fields for `chartType: "area"`. Whether an area chart is what the data calls for, and how to
treat it so it stays readable, are in `chart-choice`; the fields every chart shares (axes,
series, data labels, text, `style`) are in `slide-json-chart`.

## Data

`categories` run along the area in order; each series carries one value per category in
`values` and is drawn as one filled area in its `color`.

```json
{"type": "chart", "chartType": "area", "stacked": true, "x": 192, "y": 216, "width": 1536, "height": 700,
 "categories": ["A", "B", "C", "D"],
 "series": [{"name": "Series 1", "values": [12, 15, 18, 21]}, {"name": "Series 2", "values": [8, 9, 9, 13]}]}
```

## Fields of its own

- `stacked: false` (default) overlaps the areas; `stacked: true` stacks them.
- A series is one area: colour it with the series `color`.

## Axes

`yAxis` is the value axis; `xAxis` runs along the categories.

## Label positions

An area takes no `dataLabels.position`.
