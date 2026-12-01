---
description: "Read when a slide-JSON slide carries a radar chart — lineWidth, markerSize, setting the rings with valueAxis, and worked examples. Which chart the data calls for, and its spoke and series limits, are in chart-choice; the shared style fields are in slide-json-media"
tags: [composer-pptx]
---

Radar (spider) charts for comparing a few options across several criteria.

## Design points
- Markers are shown by default (`markers: false` for plain lines)
- Each category is one spoke; each series is one closed line
- Set `valueAxis` `min` / `max` / `majorUnit` so the rings match the scoring scale

The series, category and scale limits past which this chart stops being readable are in
`chart-choice`, which the HTML composer reaches too.

## Style-adjustable properties

Radar's own, shared with line and read for no other type. The nine every chart shares are in
`slide-json-media`; `gridline*` draws radar's rings.

- `lineWidth`: outline thickness (default: 2.5pt)
- `markerSize`: marker size (default: 8)

```json
"style": {"lineWidth": 2.5, "markerSize": 8}
```

## Axis control

```json
"valueAxis": {"min": 0, "max": 5, "majorUnit": 1, "gridlines": true}
```

## Additional properties

- `title`: chart title text
- `titleFontSize`: title font size (default: 14)
- `titleFontColor`: title color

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
          "valueAxis": {"min": 0, "max": 5, "majorUnit": 1}
        }
      ]
    }
  ]
}
```
