- **Charts take axis titles, per-series and per-point labels and markers, text styles and frames.**
  Axes take a `title`. Data labels are set on the chart, a series or one point (`dataLabel`):
  their content, `position`, `numberFormat`, a point's own `text`, and `false` to drop one
  label. A series or a point takes its own `marker` (ten shapes, `size`, `fill` for hollow
  or white markers, `lineWidth`), `lineWidth` and `dashStyle`; a point takes its own
  `color`; `legend: false` leaves a series out of the legend. The text object `font`
  (`size`, `color`, `bold`, `italic`, `family`) sets the title, the axis titles, the tick
  labels, the legend, the data labels and a donut's new `centerLabel`. Axes take
  `tickLabels` (`numberFormat`, `rotation`, `position`, `font`); labels take a box
  (`fill`, `opacity`, `line`), a `separator` and, on a pie, `leaderLines`. Series and points
  take a border (`line`, `lineWidth`, `dashStyle`) and an `opacity`; a pie or donut slice
  takes an `explosion`. `style.chartArea` and `style.plotArea` set the chart's background
  and plot area, and `style.titlePosition: "topLeft"` puts the title at the top left.
  Japanese chart text is drawn in the deck's full-width font, and a Japanese vertical axis
  title is set vertically. A scatter chart's `dataLabels` now draws labels; lint used to
  report them as `chart-field-no-effect`. Every chart field is in the new `slide-json-chart`
  guide, and the chart guides now say to draw a chart natively and draw by hand only what
  its fields cannot express. Local mode and the AWS stack (SdpmRuntime and SdpmData).
