---
description: "Read when a slide-JSON slide carries a bar, column, horizontal or stacked bar chart — gapWidth and overlap, axis control and worked examples. Which chart the data calls for is in chart-choice; the style fields every type shares are in slide-json-media"
tags: [composer-pptx, translate]
---

Fields for `chartType: "bar"` — vertical, horizontal and stacked. Whether a bar chart is what
the data calls for, and how to treat it so it stays readable, are in `chart-choice`.

## Variations
- `stacked: true` → stacked bar
- `horizontal: true` → horizontal bar
- Both → horizontal stacked bar

## Bar's own properties

Read for no other type. The nine every chart shares are in `slide-json-media`. The two are
read from different places, so where you write them matters:

- `gapWidth` — space between bars (default: 80 clustered, 60 stacked; lower is tighter).
  Taken from the element first, then from `style`, so a style may set the deck's gap and one
  slide may override it.
- `overlap` — clustered-series overlap (default: -10). **Element only**, and only when
  `stacked` is false. In `style` it is read by nothing and silently does nothing.

```json
{"type": "chart", "chartType": "bar", "overlap": -10, "style": {"gapWidth": 60}}
```

## Axis control

```json
"valueAxis": {"min": 0, "max": 100, "majorUnit": 20, "gridlines": true, "line": "none", "tickMark": "none"},
"categoryAxis": {"tickMark": "none"}
```

- `gridlines: false` removes gridlines entirely
- `line: "none"` hides the axis line
- `tickMark: "none"` hides tick marks

## Additional properties

Its own; `title`, `titleFontSize`, `titleFontColor` and `numberFormat` are read for every
type and are in `slide-json-media`.

- `pointColors`: per-bar colors `{"0": "#FF0000", "2": "#00FF00"}` (index → color)
## JSON: Vertical bar (comparison)

(Example coordinates assume 16:9 canvas H=1080. Adjust y/height for other ratios.)

```json
{
  "slides": [
    {
      "layout": "content",
      "title": "Latency Comparison",
      "elements": [
        {
          "type": "chart",
          "chartType": "bar",
          "x": 58, "y": 173, "width": 1804, "height": 750,
          "categories": ["Lambda", "ECS", "EC2"],
          "series": [
            {"name": "p50 (ms)", "values": [12, 45, 89], "color": "#FF9900"},
            {"name": "p99 (ms)", "values": [34, 120, 250], "color": "#41B3FF"}
          ],
          "dataLabels": true,
          "numberFormat": "#,##0"
        }
      ]
    }
  ]
}
```

## JSON: Horizontal bar (cost comparison)

```json
{
  "slides": [
    {
      "layout": "content",
      "title": "Monthly Cost",
      "elements": [
        {
          "type": "chart",
          "chartType": "bar",
          "horizontal": true,
          "x": 58, "y": 173, "width": 1804, "height": 750,
          "categories": ["Lambda", "ECS", "EC2"],
          "series": [
            {"name": "Cost ($/month)", "values": [120, 450, 890]}
          ],
          "dataLabels": true,
          "numberFormat": "$#,##0"
        }
      ]
    }
  ]
}
```

## JSON: Stacked bar (breakdown)

```json
{
  "slides": [
    {
      "layout": "content",
      "title": "Cost Breakdown",
      "elements": [
        {
          "type": "chart",
          "chartType": "bar",
          "stacked": true,
          "x": 58, "y": 173, "width": 1804, "height": 750,
          "categories": ["Lambda", "ECS", "EC2"],
          "series": [
            {"name": "Compute", "values": [80, 300, 600]},
            {"name": "Storage", "values": [20, 80, 150]},
            {"name": "Network", "values": [20, 70, 140]}
          ]
        }
      ]
    }
  ]
}
```
