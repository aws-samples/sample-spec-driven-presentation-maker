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

## When it is the right part

The point of the slide is a mechanism, and seeing it run makes it clear: motion that is
computed, many things moving at once, chance, a process that builds over time. Motion that
steps through fixed states is built with native slides, one `override` step each, and a
PDF keeps every step.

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
- **It plays from `block.onShow`** and keeps going, so it is in motion whenever the slide is
  on screen.
- **Quiet.** Few colours from the deck's style, and the accent on the thing the point is
  about.
