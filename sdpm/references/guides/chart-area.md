---
description: "Read when a slide-JSON slide carries an area or stacked-area chart — its own fields, axis control and worked examples. Which chart the data calls for, and where one stops being readable, are in chart-choice; the style fields every type shares are in slide-json-media"
tags: [composer-pptx]
---

Area charts for volume over time and stacked share of a total.

## Design points
- `stacked: false` (default) for overlapping areas; `stacked: true` for stacked area charts
- Use `stacked: true` when showing how components add up to a total
- Keep series ordered with the largest or most stable component at the bottom

The series, category and scale limits past which this chart stops being readable are in
`chart-choice`, which the HTML composer reaches too.

## Style-adjustable properties

Nothing of its own: every field this type reads is one of the nine in `slide-json-media`'s
`style` object, which lists them once for all chart types.

## Axis control

```json
"valueAxis": {"min": 0, "max": 500, "majorUnit": 100, "gridlines": true, "line": "none", "tickMark": "none"},
"categoryAxis": {"tickMark": "none"}
```

## Additional properties

- `title`: chart title text
- `titleFontSize`: title font size (default: 14)
- `titleFontColor`: title color
- `numberFormat`: data label format (e.g. `"#,##0"`)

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
