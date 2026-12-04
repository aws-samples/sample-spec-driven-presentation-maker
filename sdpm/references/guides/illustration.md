---
description: "Read when a slide's visual is an illustration — a thing, a place or a scene drawn from shapes — and in the layout pass when any slide's is. What can be drawn, what the layout pass fixes for it, and how a script builds it"
tags: [composer-pptx]
---

# Illustration

Shapes draw pictures, not only diagrams. Every fill, line, text and effect field of the
shape, freeform and textbox elements works in a drawing (`slide-json-elements`,
`slide-json-effects`, `freeform` say what a surface, a stroke or a run of text can be), and
together they reach any subject at any level of detail. The result stays editable in
PowerPoint and shows exactly the parts the slide talks about. An illustration is the slide's
figure, at whatever scale and with whatever labelling the slide needs, drawn in the style's
palette and at the style's level of illustration.

## Layout pass

Give an illustration slide one region that holds the drawing and its labels, with the aspect
ratio of the subject as it is seen, and leave it undivided. Name it `illustration`.

When the deck has more than one illustration, the region's `_comment` names what they share,
so composers working apart draw alike: the viewing angle and the light, and which style tokens
the surfaces and the highlighted part take. How much to draw and how to draw it belong to the
composer who draws. A deck with one illustration needs no `_comment` on its region.

## Drawing

Draw the picture as well as shapes allow: the subject recognisable at a glance, each named part
in the shape and number the subject has it, at the detail and in the manner the subject calls
for. The outline's `visual` says what the picture must show; how it looks is yours, within the
style's palette and its level of illustration, and alike with the deck's other illustrations
where the region's `_comment` says so.

Draw in `run_python`: the script computes the geometry and writes the slide JSON, so a count is
a loop and an angle or a scale is a parameter. Then build, look at the preview and redraw until
the picture reads as its subject at a glance and every named part is visible, at its count, and
labelled clear of the drawing and of the other labels.

- Faces of one colour in one layer can share one freeform with several paths (`freeform`,
  Multi-Path), so hundreds of parts stay tens of shapes and the build stays fast.
- Numbers in labels come from the same variables the drawing uses, so picture and text agree.
- The picture is delivered as one `group` (`slide-json-elements`): its `alt` says what the
  picture shows, the drawn layers and leader lines are `decorative`, and the labels stay text.
  The region element stays where the layout pass wrote it, outside the group.
