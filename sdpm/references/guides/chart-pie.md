---
description: "Read when a slide-JSON slide carries a pie or donut chart — its numberFormat and holeSize fields and worked examples. Which chart the data calls for, the six-category limit and what belongs in a donut hole are in chart-choice; the style fields every type shares are in slide-json-media"
tags: [composer-pptx, translate]
---

Fields for `chartType: "pie"` and `"donut"`. Whether a pie is what the data calls for, and how
to treat it so it stays readable, are in `chart-choice`.

## Design points
- `numberFormat` defaults to `"0%"`; the donut's `holeSize` is a percentage of the diameter

## Style-adjustable properties

Nothing of its own: every field this type reads is one of the nine in `slide-json-media`'s
`style` object, which lists them once for all chart types.

## Additional properties

Its own; `title`, `titleFontSize`, `titleFontColor` and `numberFormat` are read for every
type and are in `slide-json-media`.

- `holeSize`: donut hole size in % (donut only)
## JSON: Cost breakdown

(Example coordinates assume 16:9 canvas H=1080. Adjust y/height for other ratios.)

```json
{
  "slides": [
    {
      "layout": "content",
      "title": "Cost Distribution",
      "elements": [
        {
          "type": "chart",
          "chartType": "pie",
          "x": 300, "y": 173, "width": 1320, "height": 750,
          "categories": ["Compute", "Storage", "Network", "Other"],
          "series": [
            {"name": "Cost", "values": [45, 25, 20, 10]}
          ],
          "dataLabels": true
        }
      ]
    }
  ]
}
```

## JSON: Custom colors

```json
{
  "slides": [
    {
      "layout": "content",
      "title": "Resource Allocation",
      "elements": [
        {
          "type": "chart",
          "chartType": "pie",
          "x": 300, "y": 173, "width": 1320, "height": 750,
          "categories": ["CPU", "Memory", "Disk"],
          "series": [
            {
              "name": "Usage",
              "values": [60, 25, 15],
              "colors": ["#FF9900", "#41B3FF", "#AD5CFF"]
            }
          ],
          "dataLabels": true,
          "numberFormat": "#,##0 GB"
        }
      ]
    }
  ]
}
```

## JSON: Donut, with holeSize

```json
{
  "slides": [
    {
      "layout": "content",
      "title": "Monthly Cost Breakdown",
      "elements": [
        {
          "type": "chart",
          "chartType": "donut",
          "x": 300, "y": 173, "width": 1320, "height": 750,
          "categories": ["Compute", "Storage", "Network", "Database", "Other"],
          "series": [
            {"name": "Cost", "values": [45, 25, 15, 10, 5]}
          ],
          "dataLabels": true
        }
      ]
    }
  ]
}
```
- `donut` is a variant of `pie`; `holeSize` sets its hole. What belongs in the hole is in
  `chart-choice`. To put it there, overlay a `textbox` centred on the chart's box.
