---
description: "Read when a slide-JSON slide carries a bar, column, horizontal or stacked bar chart — its data shape, stacked, horizontal, gapWidth and overlap, which axis is the value axis in each orientation, and the label positions it takes. Which chart the data calls for is in chart-choice; the fields every chart type shares are in slide-json-chart"
tags: [composer-pptx, translate]
---

Fields for `chartType: "bar"` — vertical, horizontal and stacked. Whether a bar chart is what
the data calls for, and how to treat it so it stays readable, are in `chart-choice`; the
fields every chart shares (axes, series, point overrides, data labels, text, `style`) are in
`slide-json-chart`.

## Data

`categories` names the bars; each series carries one value (or `null`) per category in
`values`. Each series is one bar per category, in the series `color`.

```json
{"type": "chart", "chartType": "bar", "x": 192, "y": 216, "width": 1536, "height": 700,
 "categories": ["A", "B", "C"],
 "series": [{"name": "Series 1", "values": [10, 20, 30]}, {"name": "Series 2", "values": [15, 10, 25]}]}
```

## Fields of its own

Element fields:

- `stacked: true` stacks the series; `horizontal: true` lays the bars sideways; both give a
  stacked horizontal bar.
- `gapWidth` — space between bars, an integer 0–500 (default: 80 clustered, 60 stacked; lower
  is tighter, 0 closes the gaps).
- `overlap` — clustered-series overlap, an integer −100–100 (default: −10). Only when
  `stacked` is false; stacked bars always overlap fully.

## Axes

On a vertical bar `yAxis` is the value axis and `xAxis` runs along the categories. On a
horizontal bar the value axis is `xAxis` and the categories run down `yAxis`, so the scale
(`min`, `max`, `majorUnit`) and `tickLabels.numberFormat` go on `xAxis`.

## Label positions

`dataLabels.position`: `center`, `insideEnd`, `insideBase`, `outsideEnd` on a clustered bar;
`center`, `insideEnd`, `insideBase` on a stacked one.
