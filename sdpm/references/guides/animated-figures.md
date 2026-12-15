---
description: "Read when a PPTX slide explains how something works and motion computed in code would show it — many things moving at once, chance, a process over time — whether an htmlBlock is the right part, which parts of the slide go in it, and how to keep the figure quiet. Experimental"
tags: [orchestrator, composer-pptx]
---

# Animated figures

An animated figure is an `htmlBlock` that plays a mechanism with no one touching it: work
flowing through stages, a line forming at a counter, a network growing. Its element and
HTML file are in `slide-json-html-block`; it is experimental, so tell the user when you
hand over a deck that has one.

This guide is the default. What the brief or the user asks for comes first.

## What a block can draw

A block draws with SVG, a 2D canvas, and HTML and CSS; builds solids with CSS 3D
transforms; moves with CSS transitions and animations, custom properties registered with
`@property`, View Transitions, and a script that redraws every frame. It comes with ECharts,
D3 with its map projections, and the land of the world as data. It answers a click, a drag,
a double-click, the wheel and a trackpad pinch.

## When it is the right part

The point of the slide is a mechanism, and seeing it run makes it clear: motion that is
computed, many things moving at once, chance, a process that builds over time. A change
between a few fixed states needs no block: native parts draw it, and a PDF keeps it.

In the outline, `visual` says what the motion shows. What the presenter says while it
plays goes in the speaker notes.

## What goes in the block

Only what moves, and the names that point at places in it. Everything that stays still is
a native slide part: the title, the takeaway, the explanation, a fixed diagram or label
beside the motion, a note. The block's box is only as large as the motion; it draws no
cards, panels or frames, and no ground of its own: it sits on the slide's background.

## Building it

- **One idea.** The figure shows the one thing the slide says, and nothing beside it.
- **No sentences in the block.** The explanation is slide text; the block carries at most
  the names that point at places in the figure.
- **The picture is a moment that shows the point.** `block.still` is the frame a PDF and
  the preview keep: draw the state in which the conclusion can be seen, not the empty start.
  For motion that ends, that is its last state.
- **What the motion shows decides how it plays.** It starts from `block.onShow` either way.
  A mechanism that repeats (things flowing, circulating, going back and forth, crowding)
  loops, in motion whenever the slide is on screen. A process that ends (assembling,
  stacking up, filling, spreading to its limit) plays once and stays on its last state.
- **Motion that ends gets a replay button**: the symbol ↻ alone, small, in a corner of the
  block, shown once the motion stops and hidden while it plays. The speaker notes say it is
  there. A press counts as operating the block, so from then on the button is what plays it
  again.
- **And a control that moves its time**: beside the replay button, a control the presenter
  drags to set the moment shown, back and forth across the whole run, so they can stop at a
  step, go back to an earlier one and go on. The figure at a moment is the same whether it
  was played to or set: the play and the control both set one time value the figure is drawn
  from, and any chance in it is drawn in advance. It is shown throughout, while the motion plays too, and setting it
  stops the play. The speaker notes say it is there.
- **Quiet.** Few colours from the deck's style, and the accent on the thing the point is
  about.
