---
description: "Read before drawing a slide's visual in slide JSON, a diagram or a picture alike: how far shapes go, where the style's rules stop, and how a drawing is built and delivered"
tags: [composer-pptx]
---

# Drawing

Every drawn visual, a diagram, a picture or anything between, is built from the same shapes,
and they go as far as you take them. Draw each one as well as shapes allow: what it shows
reads at a glance, each thing it names appears in its real shape and number, at the detail
and in the manner the content calls for. The outline's `visual` says what must be shown; the
composition, the detail and the manner are yours.

A physical thing or place the audience should picture (a machine, a component, a room, a
building, a site) is drawn as it looks: its body, its parts where they really sit, their
shapes, their surfaces, seen from the view that shows them best. A box carrying the thing's
name stands for the thing without showing it, so the audience still has to imagine it. What
has no appearance of its own (a network, a flow, a hierarchy, a set of numbers) is drawn as
its structure; a picture and a structure can share one slide, the picture showing the thing
and the structure drawn over or beside it.

Aim high. A few rectangles standing for a machine are a pictogram, the least a picture can be;
the target is a drawing that rewards a second look: the subject's own silhouette, its parts in
their own shapes, surfaces with their material, depth and light, as much detail as the slide's
point can use. Draw what the subject is generally known to look like; the facts the slide
states (counts, sizes, figures) come from the sources and the drawing agrees with them.

A drawing of what its subject is generally known to look like is presented as the subject
itself: its title and labels name the thing, with no caption qualifying the drawing. When the
drawing changes a count or a placement from the real thing, one short note beside it says what
was changed.

## What shapes reach

Every field that `slide-json-elements`, `slide-json-effects` and `freeform` document works in a
drawing: preset shapes; freeforms of straight, Bézier and arc segments, several paths in one
shape; solid, gradient, pattern and picture fills; strokes with their caps and joins; opacity,
shadow, glow, soft edge; warped text. Together they give depth (a projection, faces toned by
their angle to a light, size, tone and opacity falling with distance), curvature, texture,
light, and form that grows from a rule. A drawing can be as plain or as rich as its content
calls for.

## The style

The style sets the palette, the type, the elements that recur across slides and how much a
slide holds. Where a drawing uses the style's components (its nodes, cards, connectors and
icons), they look as the style defines them. Everything else in the drawing is yours: depth,
shading, texture and light belong to the drawing, and the style's rules for its components,
flat or unshadowed, describe those components only. Colours come from the style's tokens.

## Building it

Draw in `run_python`: the script computes the geometry and writes the slide JSON, so a count is
a loop and an angle or a scale is a parameter. A part is a function of its position and size,
called once per instance; a subject with depth is modelled in its own units and drawn through
one projection to slide pixels, back to front, each face toned by its angle to the light. Then build, look at the preview and redraw until
the drawing reads at a glance and every named thing is visible, at its count, and labelled clear
of the drawing and of the other labels.

- Faces of one colour in one layer can share one freeform with several paths (`freeform`,
  Multi-Path), so hundreds of parts stay tens of shapes and the build stays fast.
- Numbers in labels come from the same variables the drawing uses, so drawing and text agree.
- A drawing is delivered as one `group` (`slide-json-elements`): its `alt` says what the drawing
  shows, the drawn layers and leader lines are `decorative`, and the labels stay text.
