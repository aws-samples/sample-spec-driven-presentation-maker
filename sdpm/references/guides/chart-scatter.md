---
description: "Read when a slide-JSON slide carries an XY scatter chart — points in place of categories and values, the marker size, setting the axes with yAxis and xAxis, and a worked example. Which chart the data calls for, and where one stops being readable, are in chart-choice; the shared style fields are in slide-json-media"
tags: [composer-pptx, translate]
---

Fields for `chartType: "scatter"`. Whether a scatter chart is what the data calls for, and how
to treat it so it stays readable, are in `chart-choice`.

## Design points
- Each series carries `points`, a list of `[x, y]` number pairs, in place of `values`; the
  chart takes no `categories`
- Every point is a marker in the series `color`, with no line between the points
- The markers carry no labels: `dataLabels` has no effect on a scatter chart
- The axes carry no titles, so the chart `title` names both units

## Fields of its own

Read for scatter, line and radar. An element field. The eight `style` fields every chart
shares are in `slide-json-media`.

- `marker`: `size`, an integer 2–72 (default: 8)

```json
"marker": {"size": 8}
```

## Axis control

Both axes are numeric. `yAxis` sets the Y axis and `xAxis` the X range; without `min` / `max`
an axis scales to the points.

```json
"yAxis": {"min": 0, "max": 60, "majorUnit": 10, "gridlines": true, "line": "none", "tickMark": "none"},
"xAxis": {"min": 0, "max": 1200, "tickMark": "none"}
```

## JSON: Latency by memory

(Example coordinates assume 16:9 canvas H=1080. Adjust y/height for other ratios.)

```json
{
  "slides": [
    {
      "layout": "content",
      "title": "Latency by Memory Allocation",
      "elements": [
        {
          "type": "chart",
          "chartType": "scatter",
          "x": 192, "y": 216, "width": 1536, "height": 700,
          "series": [
            {"name": "Lambda", "points": [[128, 45], [256, 30], [512, 22], [1024, 18]], "color": "#FF9900"},
            {"name": "Fargate", "points": [[128, 60], [512, 35], [1024, 25]], "color": "#41B3FF"}
          ],
          "legend": true,
          "yAxis": {"min": 0},
          "title": "Latency (ms) by memory (MB)"
        }
      ]
    }
  ]
}
```
