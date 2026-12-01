---
description: "Read when a slide-JSON slide carries a line or trend chart — lineWidth, markerSize, smoothing, axis control and worked examples. Which chart the data calls for is in chart-choice; the style fields every type shares are in slide-json-media"
tags: [composer-pptx]
---

Line charts for time-series and trend data.

## Design points
- Markers are shown by default (data points are clear)
- `smooth: true` for smooth curves (good for trend display)

The series, category and scale limits past which this chart stops being readable are in
`chart-choice`, which the HTML composer reaches too.

## Style-adjustable properties

Line's own, shared with radar and read for no other type. The nine every chart shares are in
`slide-json-media`.

- `lineWidth`: line thickness (default: 2.5pt)
- `markerSize`: marker size (default: 8)

```json
"style": {"lineWidth": 2.5, "markerSize": 8}
```

## Axis control

```json
"valueAxis": {"min": 0, "max": 1000, "majorUnit": 200, "gridlines": true, "line": "none", "tickMark": "none"},
"categoryAxis": {"tickMark": "none"}
```

## Additional properties

- `title`: chart title text
- `titleFontSize`: title font size (default: 14)
- `titleFontColor`: title color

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
          "markers": false,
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
