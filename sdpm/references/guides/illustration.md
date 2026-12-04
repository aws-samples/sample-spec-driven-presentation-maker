---
description: "Read when a slide's visual is an illustration — a thing, a place or a scene drawn from shapes — and in the layout pass when any slide's is. What can be drawn, what the layout pass fixes for it, and how a script builds it"
tags: [composer-pptx]
---

# Illustration

Shapes draw pictures, not only diagrams. Every fill, line, text and effect field of the
shape, freeform and textbox elements works in a drawing (`slide-json-elements`,
`slide-json-effects`, `freeform` say what a surface, a stroke or a run of text can be), and
together they reach any subject at any level of detail. The result stays editable in
PowerPoint and shows exactly the parts the slide talks about; drawn from shapes alone, it
carries no image rights. An illustration is the slide's figure, at whatever scale and with
whatever labelling the slide needs, drawn in the style's palette and at the style's level of
illustration.

## Layout pass

Give an illustration slide one region that holds the drawing and its labels, with the aspect
ratio of the subject as it is seen, and leave it undivided: where each part lands follows from
the subject's dimensions and the viewpoint, so the content composer finds it by drawing. Name
it `illustration`.

Its `_comment` carries what the deck's illustrations share, so composers working in parallel
draw alike: the projection and the viewing angle, the light direction, the level of detail, which style tokens fill the surfaces and which
mark the highlighted parts, and where the labels go. Write it once for the deck and repeat it
on every illustration region, adding only what one slide needs beyond it.

## Drawing

The outline's `visual` gives the subject, the parts to show and label, their counts and
relations, and how it is seen; the region's `_comment` gives the shared way of drawing.
Draw the slide in one `run_python` script that writes the slide JSON, then build, look at
the preview and change parameters, not coordinates.

- **Model the subject.** Describe it in its own units. Each part is a function of its
  position and size, called as many times as the subject has it, so a count in the outline is
  a loop bound. A subject with depth gets one projection function from model points to slide
  pixels; changing the angle or the scale then redraws everything.
- **Order and shade.** Draw back to front. On a solid, a face's tone comes from its orientation
  to the light, in steps of the style's tokens, and only faces turned toward the viewer are
  drawn.
- **Bundle.** All faces of one colour in one depth layer go into one freeform with several
  paths (`freeform`, Multi-Path), so hundreds of parts stay tens of shapes and the build stays
  fast. Give each layer's freeform the region's box: path coordinates are then region pixels.
- **Curves.** Curved outlines are cubic Béziers or a smooth curve through a list of points;
  circles, ellipses and rings are preset `oval` and `donut`.
- **Depth and light.** Linear and radial gradients, stacked shapes of falling opacity, glow and
  soft edge give shading, haze and light; size, tone and opacity can all follow depth.
- **Labels.** The script knows where each named part landed: put its label outside the
  drawing, in the label side the `_comment` gives, and draw a leader line from the part's
  projected point to it. Label text uses the style's text tokens, and numbers in it (a count,
  a size) come from the same variables the drawing uses, so picture and text agree.

Deliver the picture as one `group` (`slide-json-elements`): its `alt` says what the picture
shows, the drawn layers and leader lines are `decorative`, and the labels stay text. The
region element stays where the layout pass wrote it, outside the group.

Check the preview against the `visual`: every named part is visible, at its count, and
labelled, and each label stands clear of the other labels and of the drawing.
