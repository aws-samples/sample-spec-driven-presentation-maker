---
description: "Read when a slide-JSON slide carries an XY scatter chart — points in place of categories and values, its markers, its two value axes and the label positions it takes. Which chart the data calls for, and where one stops being readable, are in chart-choice; the fields every chart type shares are in slide-json-chart"
tags: [composer-pptx, translate]
---

Fields for `chartType: "scatter"`. Whether a scatter chart is what the data calls for, and how
to treat it so it stays readable, are in `chart-choice`; the fields every chart shares (axes,
series, point overrides, data labels, markers, text, `style`) are in `slide-json-chart`.

## Data

Each series carries `points`, a list of `[x, y]` number pairs, in place of `values`; the chart
takes no `categories`. Every point is a marker in the series `color`, with no line between the
points. A point override's key is the point's position in `points`.

```json
{"type": "chart", "chartType": "scatter", "x": 192, "y": 216, "width": 1536, "height": 700,
 "series": [{"name": "Series 1", "points": [[1, 4], [2, 3], [4, 6], [5, 5]]},
            {"name": "Series 2", "points": [[1, 7], [3, 8], [5, 9]]}]}
```

## Fields of its own

- `marker` on the chart, a series or a point sets each point's shape, size and fill.
- A data label's `value` is the point's Y.

## Axes

Both axes are numeric: `xAxis` is X and `yAxis` is Y, each with its own `min`, `max`,
`majorUnit` and `tickLabels.numberFormat`; without `min` / `max` an axis scales to the points.

## Label positions

`dataLabels.position`: `center`, `left`, `right`, `above`, `below`.
