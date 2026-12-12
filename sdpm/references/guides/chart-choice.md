---
description: "Read when a slide shows numbers, in an outline's visual or while building the slide — which chart the data shape calls for, how to treat each type so it stays readable, and the series, category and scale limits past which it is not. Either deck format"
tags: [composer, orchestrator, style]
---

# Choosing a chart

The data's shape picks the chart, not the other way round. These limits hold wherever the
chart is drawn — a native PPTX chart or an HTML one — because they are about what a person can
read off it in the seconds a slide gets, not about what a renderer can produce. How the chart
is written is the format's: `slide-json-chart` and the per-type guides for slide JSON,
`slide-html-scripts` for an HTML deck's chart libraries. A slide-JSON chart is drawn
natively, and only what its fields cannot express is drawn by hand on top of it.

## Which chart

| The data | Chart | Because |
|---|---|---|
| Values compared across a few named things | bar / column | Length off a common baseline is the comparison a person reads most accurately |
| The same comparison with long names, or many of them | horizontal bar | The labels get the room they need |
| Components adding up to a total, compared across things | stacked bar | One bar carries both the total and its parts |
| A value over time, or a trend | line | The eye follows the slope; the gap between points means elapsed time |
| Volume over time, or a stacked share of a total over time | area | The filled area says magnitude as well as direction |
| Parts of one whole, at one moment | pie / donut | The whole is the circle, and that is the claim |
| A few options scored on several criteria | radar | One closed outline per option, compared as a shape |
| Two measures of the same things, and how they move together | scatter | Each thing sits where its two values put it, so a trend, a cluster or an outlier reads as a shape |
| One figure that is the claim | not a chart | A big number, per `visual-forms` |
| Exact values a reader will compare row by row | not a chart | A table: its treatment is in `design-rules`, its slide-JSON fields in `table`, and an HTML deck builds it as table markup and CSS |

Two charts of the same kind side by side beat one chart carrying two kinds of thing.

## Where a chart stops being readable

- **Pie or donut: 6 categories.** Past that the small slices are neither readable nor
  comparable. Group the tail into one "other" slice, or use a bar chart.
- **Stacked area: 2 to 5 series.** Only the bottom layer sits on a flat baseline, so past
  five layers nobody can compare the ones above it.
- **Unstacked area: 2 series.** A front series hides the one behind it. Use lines instead.
- **Radar: 3 to 8 categories, 2 to 3 series.** Fewer than three spokes is not a shape; more
  than eight is a crowd. Overlapping outlines stop being separable past three.
- **Scatter: up to 4 series.** Past that the marker colours stop being separable where the
  clusters overlap.
- **One scale per chart.** Two series whose magnitudes differ by an order crush the smaller
  one into the axis. Split them into two charts, or plot an index or a ratio instead.
- **Radar categories share one scale**, or the outline's shape is an artefact of the units.
- **A label that overlaps is worse than no label.** Where segments or points sit too close to
  carry their own values, drop the labels and let the axis do the work.

## Treating each type so it stays readable

Renderer-independent, like the limits above. Which field does it is the format's.

- **Bar.** A single series needs no legend; the category axis already names the bars. On a
  stacked bar, turn the data labels off once a segment is under about a tenth of the total —
  the labels overlap and stop being readable before the segments do.
- **Line.** Markers earn their place when the reader is meant to see the individual
  observations; smooth the line only for a trend, because smoothing invents values between
  the points you measured.
- **Area.** Order the series with the largest, or the most stable, at the bottom. Only the
  bottom layer sits on a flat baseline, so put the one that has to be read accurately there.
- **Pie and donut.** Label shares as percentages when the claim is the proportion, and as
  amounts when the reader needs the magnitude; do not do both. A donut's hole is for the
  total the slices add up to, which is the one number a pie cannot show.
- **Radar.** Set the rings to the scoring scale, not to the data's range — a 1-to-5 assessment
  drawn on a 2.8-to-4.1 axis reads as a far bigger spread than it is.
- **Scatter.** Both axes are measures, so the chart names both units. Plot one series per
  group the claim compares, and vary the marker shape per group too; a single series is the
  usual case. Name only the points the claim names.

## What the chart still owes

A chart is a claim, so `verify` applies to it whole: the numbers are the evidence's, the axis
and legend labels say what the thing is and in what unit, and a truncated axis is only
truncated where that is the point and is marked. A chart whose title states the finding rather
than naming the dataset is doing its job.
