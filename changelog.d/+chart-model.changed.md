- **Breaking: chart fields are one model — chart, axes, series, points.** A field that means
  the same thing has the same name on every chart type, and the build no longer reads the
  old names; lint's `chart-renamed-field` shows what the field becomes on that chart. The
  renames: `valueAxis` is `yAxis` (`xAxis` on a horizontal bar), the `tickMark` of
  `categoryAxis` goes to `xAxis` (`yAxis` on a horizontal bar), `markers: false` is
  `marker: {"shape": "none"}`, `numberFormat` is `dataLabels.numberFormat`,
  `style.markerSize` is `marker.size`, `style.lineWidth` is the element's `lineWidth`,
  `style.gapWidth` is the element's `gapWidth`, `pointColors`, `colors` and `_pointXml` are
  a series' `pointOverrides` (`color`, or a `gradient` in the form a shape takes),
  `style.fontColor` and `style.fontSize` are `style.font.color` and `.size`, and
  `titleFontSize` and `titleFontColor` are `style.titleFont.size` and `.color`. A chart
  imported from a PPTX and not edited is still rebuilt from its `_chartXml` and comes out
  as before, and lint says nothing about it. Lint reports a field that has no effect on the
  chart's type as `chart-field-no-effect`, which takes over `chart-holeSize-wrong-type` and
  `chart-stacked-wrong-type`; a chart with no valid `chartType` gets no `holeSize`
  diagnostic. Gridlines with `style.gridlineDash: "dot"` are drawn as OOXML `sysDot`, the
  dotted line a shape's or a series' `dot` is, where they were `dot`. The chart's
  `dashStyle` takes the eight dash names and draws the lines of a line or radar chart.
  `style.font.color` now reaches the tick labels and the legend as well as the title and
  the data labels, as the guide said it did. An invalid value in `style` no longer stops
  the build: that key takes its default and lint reports it. `holeSize` is written only as
  an integer from 10 to 90; another value leaves the template's hole (50) and lint reports
  it. Local mode and the AWS stack (SdpmRuntime and SdpmData).
