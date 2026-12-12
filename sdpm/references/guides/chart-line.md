---
description: "Read when a slide-JSON slide carries a line or trend chart — lineWidth, the marker, smoothing, axis control and worked examples. Which chart the data calls for is in chart-choice; the style fields every type shares are in slide-json-media"
tags: [composer-pptx, translate]
---

Fields for `chartType: "line"`. Whether a line chart is what the data calls for, and how to
treat it so it stays readable, are in `chart-choice`.

## Design points
- Each point has a circle marker by default (`marker: {"shape": "none"}` for a plain line);
  `smooth: true` curves the line between points

## Fields of its own

Line's own, shared with radar (`marker` also with scatter) and read for no other type. Both
are element fields. The eight `style` fields every chart shares are in `slide-json-media`.

- `lineWidth`: line thickness in pt (default: 2.5)
- `marker`: `shape` (`circle`, the default, or `none`) and `size` (an integer 2–72, default: 8)

```json
"lineWidth": 2.5, "marker": {"size": 8}
```

## Axis control

`yAxis` is the value axis; `xAxis` runs along the categories.

```json
"yAxis": {"min": 0, "max": 1000, "majorUnit": 200, "gridlines": true, "line": "none", "tickMark": "none"},
"xAxis": {"tickMark": "none"}
```

## JSON: Load test trend

(Example coordinates assume 16:9 canvas H=1080. Adjust y/height for other ratios.)

```json
{
  "slides": [
    {
      "layout": "content",
      "title": "Load Test Results",
      "elements": [
        {
          "type": "chart",
          "chartType": "line",
          "x": 58, "y": 173, "width": 1804, "height": 750,
          "categories": ["0s", "10s", "20s", "30s", "40s", "50s", "60s"],
          "series": [
            {"name": "Throughput (req/s)", "values": [100, 450, 800, 1200, 1150, 1180, 1200], "color": "#FF9900"},
            {"name": "Latency (ms)", "values": [5, 8, 12, 15, 14, 15, 15], "color": "#41B3FF"}
          ]
        }
      ]
    }
  ]
}
```

## JSON: No markers, smooth curve

```json
{
  "slides": [
    {
      "layout": "content",
      "title": "Growth Trend",
      "elements": [
        {
          "type": "chart",
          "chartType": "line",
          "marker": {"shape": "none"},
          "smooth": true,
          "x": 58, "y": 173, "width": 1804, "height": 750,
          "categories": ["Q1", "Q2", "Q3", "Q4"],
          "series": [
            {"name": "Revenue", "values": [100, 150, 180, 250], "color": "#FF9900"}
          ],
          "dataLabels": true
        }
      ]
    }
  ]
}
```
