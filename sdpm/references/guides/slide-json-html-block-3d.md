---
description: "Read when an htmlBlock on a PPTX slide builds its figure with CSS 3D transforms — how its faces, lines and layout are built, how many faces it holds, how faces are lit and how a figure that turns under a drag keeps its clicks, as measured in PowerPoint for Mac. Experimental"
tags: [composer-pptx]
---

# Slide JSON HTML block: 3D

A block builds solids from flat elements placed in space with CSS 3D transforms
(`transform-style: preserve-3d` and a perspective). What a block is and what the build gives
it are in `slide-json-html-block`. What follows held in PowerPoint for Mac (2026-12-15).

- **Every face faces out.** Turn each face so that its front looks away from the inside of
  the solid. A face seen from its back shows its text mirrored.
- **A line through space is two strips crossed at a right angle**, along the same axis. One
  strip seen edge-on is gone; two are seen from every side.
- **Elements in 3D are placed in px.** Give the scene and every element turned in it an
  absolute position and a size in px from the stage's corner, and the perspective to that
  scene or to the element's own `transform` (`perspective(…)` first). Placed this way the
  figure stays inside its block; the same elements laid out by a CSS grid, each grid item
  carrying its own `perspective`, overflowed the block once it ran.
- **Up to about a thousand faces.** A figure of 1,152 faces turned smoothly; one of 2,048
  was slow.
- **Light follows the turn.** Give each face a brightness from the angle between its normal,
  turned with the figure, and a fixed light, and set it again whenever the figure turns. A
  solid lit this way looks far more natural than one whose faces keep fixed shades.
- **A figure that turns under a drag and holds things to click** captures the pointer once
  the pointer has moved; a click then still reaches the element under it.
