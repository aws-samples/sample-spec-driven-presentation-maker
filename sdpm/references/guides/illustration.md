---
description: "Read when a slide's visual is an illustration — a thing or a place drawn from shapes (a device, a building, a cutaway, an exploded view, a scene) — and in the layout pass when any slide's is. What can be drawn, what the layout pass fixes for it, and how a script builds it"
tags: [composer-pptx]
---

# Illustration

Shapes draw pictures, not only diagrams. Preset shapes, freeforms (straight, Bézier and arc
segments, several paths in one shape), gradient fills, opacity, glow and soft edges reach any
level of detail: a device with its parts, a board or a rack, a floor of a building, a cutaway,
an exploded view, a globe, a room, a landscape, a vehicle, food, an animal, a pattern grown
from a rule. The result stays editable in PowerPoint, carries no image rights, and shows
exactly the parts the slide talks about. An illustration is the slide's figure: a hero, or a
picture with its named parts labelled by leader lines. It is drawn in the style's palette and
at the style's level of illustration.

## Layout pass

Give an illustration slide one region that holds the drawing and its labels, with the
aspect ratio of the subject as seen from the chosen view, and leave
it undivided: where each part lands follows from the subject's dimensions and the viewpoint,
so the content composer finds it by drawing. Name it `illustration`.

Its `_comment` carries what the deck's illustrations share, so composers working in parallel
draw alike: the projection (oblique, isometric, side, top, orthographic), the viewing angle,
the light direction, the level of detail, which style tokens fill the surfaces and which
mark the highlighted parts, and where the labels go. Write it once for the deck and repeat it
on every illustration region, adding only what one slide needs beyond it.

## Drawing

The outline's `visual` gives the subject, the parts to show and label, their counts and
relations, and the kind of view; the region's `_comment` gives the shared way of drawing.
Draw the slide in one `run_python` script that writes the slide JSON, then build, look at
the preview and change parameters, not coordinates.

- **Model, then project.** Describe the subject in its own units (millimetres, rack units,
  counts). Each part is a function of its position and size, called as many times as the
  subject has it — a row, a grid, a ring — so a count in the outline is a loop bound. One
  projection function maps model points to slide pixels; changing the angle or the scale
  redraws everything. Arrays of offsets give an exploded view from the same parts.
- **Order and shade.** Draw back to front: sort faces by depth. A face's tone comes from its
  orientation to the light — top, left and right faces take three steps of one token — and
  only faces turned toward the viewer are drawn.
- **Bundle.** All faces of one colour in one depth layer go into one freeform with several
  paths (`freeform`, Multi-Path), so hundreds of parts stay tens of shapes and the build stays
  fast. Give each layer's freeform the region's box: path coordinates are then region pixels.
- **Curves.** Outlines that are curves — a nose cone, a hose, a coastline, a face — are cubic
  Béziers or a smooth curve through a list of points; circles, ellipses and rings are preset
  `oval` and `donut`.
- **Depth and light.** Linear and radial gradients, stacked shapes of falling opacity, glow and
  soft edge give shading, haze, a glow or a flame; a sphere can be dots whose size and
  brightness follow their depth.
- **Labels.** The script knows where each named part landed: put its label outside the
  drawing, in the label side the `_comment` gives, and draw a leader line from the part's
  projected point to it. Label text uses the style's text tokens, and numbers in it (a count,
  a size) come from the same variables the drawing uses, so picture and text agree.

Check the preview against the `visual`: every named part is visible, at its count, and
labelled, and each label stands clear of the other labels and of the drawing.
