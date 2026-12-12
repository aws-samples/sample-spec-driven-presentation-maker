---
description: "Read when a slide-JSON slide carries a radar chart — lineWidth, the marker, setting the rings with yAxis, and worked examples. Which chart the data calls for, and its spoke and series limits, are in chart-choice; the shared style fields are in slide-json-media"
tags: [composer-pptx, translate]
---

Fields for `chartType: "radar"`. Whether a radar chart is what the data calls for, and how to
treat it so it stays readable, are in `chart-choice`.

## Design points
- One spoke per category, one closed line per series; `marker: {"shape": "none"}` for plain
  lines
- `yAxis` `min` / `max` / `majorUnit` set where the rings fall

## Fields of its own

Radar's own, shared with line (`marker` also with scatter) and read for no other type. Both
are element fields. The eight `style` fields every chart shares are in `slide-json-media`
(on a radar, `gridline*` is what draws the rings).

- `lineWidth`: outline thickness in pt (default: 2.5)
- `marker`: `shape` (`circle`, the default, or `none`) and `size` (an integer 2–72, default: 8)

```json
"lineWidth": 2.5, "marker": {"size": 8}
```

## Axis control

```json
"yAxis": {"min": 0, "max": 5, "majorUnit": 1, "gridlines": true}
```

## JSON: Option comparison

(Example coordinates assume 16:9 canvas H=1080. Adjust y/height for other ratios.)

```json
{
  "slides": [
    {
      "layout": "content",
      "title": "Option Comparison",
      "elements": [
        {
          "type": "chart",
          "chartType": "radar",
          "x": 460, "y": 173, "width": 1000, "height": 750,
          "categories": ["Cost", "Performance", "Security", "Reliability", "Operations"],
          "series": [
            {"name": "Option A", "values": [4, 3, 5, 4, 2], "color": "#FF9900"},
            {"name": "Option B", "values": [2, 5, 3, 3, 4], "color": "#41B3FF"}
          ],
          "legend": true,
          "yAxis": {"min": 0, "max": 5, "majorUnit": 1}
        }
      ]
    }
  ]
}
```
