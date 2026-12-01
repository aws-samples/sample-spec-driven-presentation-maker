---
description: "Read when a slide-JSON slide carries a pie or donut chart — number format, the donut hole and worked examples. Which chart the data calls for, and the six-category limit, are in chart-choice; the style fields every type shares are in slide-json-media"
tags: [composer-pptx]
---

Pie/donut charts for proportions and breakdowns.

## Design points
- Percentage display by default (`numberFormat: "0%"`)
- Use `numberFormat: "#,##0"` for absolute values
- Legend is auto-placed at the bottom

The series, category and scale limits past which this chart stops being readable are in
`chart-choice`, which the HTML composer reaches too.

## Style-adjustable properties

Nothing of its own: every field this type reads is one of the nine in `slide-json-media`'s
`style` object, which lists them once for all chart types.

## Additional properties

- `title`: chart title text
- `titleFontSize`: title font size (default: 14)
- `titleFontColor`: title color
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

## JSON: Donut (center area can hold a total or label)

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
- `donut` is a variant of `pie`. Overlaying a text element on the center hole to show a total is an effective technique.
