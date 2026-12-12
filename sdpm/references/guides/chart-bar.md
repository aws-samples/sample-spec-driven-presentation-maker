---
description: "Read when a slide-JSON slide carries a bar, column, horizontal or stacked bar chart — gapWidth and overlap, the xAxis and yAxis of each orientation, per-bar colours and gradients, and worked examples. Which chart the data calls for is in chart-choice; the style fields every type shares are in slide-json-media"
tags: [composer-pptx, translate]
---

Fields for `chartType: "bar"` — vertical, horizontal and stacked. Whether a bar chart is what
the data calls for, and how to treat it so it stays readable, are in `chart-choice`.

## Variations
- `stacked: true` → stacked bar
- `horizontal: true` → horizontal bar
- Both → horizontal stacked bar

## Bar's own properties

Read for no other type. The eight every chart shares are in `slide-json-media`. Both are
element fields; `style` holds neither:

- `gapWidth` — space between bars, an integer 0–500 (default: 80 clustered, 60 stacked; lower
  is tighter, 0 closes the gaps).
- `overlap` — clustered-series overlap, an integer -100–100 (default: -10). Only when
  `stacked` is false; stacked bars always overlap fully.

```json
{"type": "chart", "chartType": "bar", "gapWidth": 60, "overlap": -10}
```

## Axis control

`yAxis` is the vertical axis and `xAxis` the horizontal one, so on a vertical bar `yAxis` is
the value axis. On a horizontal bar (`horizontal: true`) the value axis is `xAxis` and the
categories run down `yAxis`. `min`, `max` and `majorUnit` are read on the value axis only.

```json
"yAxis": {"min": 0, "max": 100, "majorUnit": 20, "gridlines": true, "line": "none", "tickMark": "none"},
"xAxis": {"tickMark": "none"}
```

- `gridlines: false` removes gridlines entirely (the value axis has them by default)
- `line: "none"` hides the axis line
- `tickMark: "none"` hides tick marks

## Additional properties

Its own; `title`, `dataLabels` and `style.titleFont` are read for every type and are in
`slide-json-media`.

- `pointOverrides` on a series: per-bar fills keyed by bar index, each `{"color": "#FF0000"}`
  or `{"gradient": {...}}` — `{"0": {"color": "#FF0000"}, "2": {"color": "#00FF00"}}`

## A gradient on one bar

A bar's `pointOverrides` entry takes a `gradient` in place of `color`, in the same form as a
shape's `gradient` (`slide-json-elements`): `angle` in degrees clockwise from the right (90 runs
top to bottom) and two or more `stops`, each a `position` from 0 to 1 and a `color`. The other
bars keep the series `color`. A chart imported from a PPTX carries its gradient bars in the
same key.

```json
{
  "type": "chart",
  "chartType": "bar",
  "x": 58, "y": 173, "width": 1804, "height": 750,
  "categories": ["Lambda", "ECS", "EC2"],
  "series": [
    {"name": "Cost", "values": [120, 450, 890], "color": "#41B3FF",
     "pointOverrides": {"2": {"gradient": {"angle": 90, "stops": [
       {"position": 0, "color": "#FF9900"}, {"position": 1, "color": "#C45500"}]}}}}
  ]
}
```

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
          "dataLabels": {"numberFormat": "#,##0"}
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
          "dataLabels": {"numberFormat": "$#,##0"}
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
