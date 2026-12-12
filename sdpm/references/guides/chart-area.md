---
description: "Read when a slide-JSON slide carries an area or stacked-area chart — its own fields, axis control and worked examples. Which chart the data calls for, and where one stops being readable, are in chart-choice; the style fields every type shares are in slide-json-media"
tags: [composer-pptx, translate]
---

Fields for `chartType: "area"`. Whether an area chart is what the data calls for, and how to
treat it so it stays readable, are in `chart-choice`.

## Design points
- `stacked: false` (default) overlaps the areas; `stacked: true` stacks them

## Shared fields only

Nothing of its own: every field this type reads is one of the eight in `slide-json-media`'s
`style` object, which lists them once for all chart types.

## Axis control

`yAxis` is the value axis; `xAxis` runs along the categories.

```json
"yAxis": {"min": 0, "max": 500, "majorUnit": 100, "gridlines": true, "line": "none", "tickMark": "none"},
"xAxis": {"tickMark": "none"}
```

## JSON: Stacked area chart

(Example coordinates assume 16:9 canvas H=1080. Adjust y/height for other ratios.)

```json
{
  "slides": [
    {
      "layout": "content",
      "title": "Monthly Compute Usage",
      "elements": [
        {
          "type": "chart",
          "chartType": "area",
          "stacked": true,
          "x": 192, "y": 216, "width": 1536, "height": 700,
          "categories": ["Jan", "Feb", "Mar", "Apr"],
          "series": [
            {"name": "Lambda", "values": [120, 150, 180, 210], "color": "#FF9900"},
            {"name": "ECS", "values": [80, 95, 90, 130], "color": "#41B3FF"}
          ],
          "legend": true,
          "dataLabels": false
        }
      ]
    }
  ]
}
```
