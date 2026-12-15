---
description: "Read when a PPTX slide should show a result that follows values the audience names or wants to try — whether an htmlBlock is the right part, which parts of the slide go in it, and how to build one whose answer reads from the figure. Experimental"
tags: [orchestrator, composer-pptx]
---

# Interactive figures

An interactive figure is an `htmlBlock` whose figure answers values changed in front of the
audience: their own numbers, a condition over a range, a choice between options. Its
element and HTML file are in `slide-json-html-block`; it is experimental, so tell the user
when you hand over a deck that has one.

This guide is the default. What the brief or the user asks for comes first.

## What a block can draw

A block draws with SVG, a 2D canvas, and HTML and CSS; builds solids with CSS 3D
transforms; moves with CSS transitions and animations, custom properties registered with
`@property`, View Transitions, and a script that redraws every frame. It comes with ECharts,
D3 with its map projections, and the land of the world as data. It answers a click, a drag,
a double-click, the wheel and a trackpad pinch.

## When it is the right part

A deck used live, where what the audience says changes what is shown, takes one: an
estimate worked out together, a sizing, a what-if in a review. When the states to show are
known and few, native parts show them, and a PDF keeps every one of them. A PDF keeps one
picture of a block.

In the outline, the slide's claim is what the figure shows in its first state, and `visual`
names the one thing the figure answers and what can be changed; the composer chooses the
controls. How to operate it goes in the speaker notes and nowhere on the slide: the title,
the takeaway and the block state findings, as on any other slide.

## What goes in the block

Go through the slide part by part and ask whether it changes when a control moves.

- **It changes, or it is a control:** the block. The controls, the figure, the values and
  labels that follow them, the working.
- **It reads the same in every state:** native slide parts. The title, the takeaway, a
  heading over a group of controls, a note, a legend whose meaning is fixed, a fixed diagram
  beside the figure, the assumptions and the source.

The block's box is only as large as what changes; the rest of the slide is built as on any
other slide, around it. The block draws no cards, panels or frames, and no ground of its
own: it sits on the slide's background.

## Building it

- **One question, answered by a relation.** The figure answers the one thing the slide asks
  by showing a relation: what the result is made of, how it moves over the range of a value
  and where the current value stands in it, where it passes a level that matters, or how two
  states differ. Leave out controls that do not serve that question.
- **The figure is the answer.** The answer reads from the figure itself, and so do what it is
  compared with and what it is made of. Numbers are labels in the figure. Its form is chosen
  as for any other figure of the deck.
- **When two states are compared, shared values apart from the differing ones.** The values
  both states share are set apart from the values in which they differ, and the controls of
  the differing values carry the colour of the state they change.
- **A value moves by amount;** a button is for a choice that has no amount.
- **The working is shown.** The formula with the current values in it, one line for each
  part, and a part that does not apply this time shown as not applying.
- **Names say what a thing is.** A control, a heading and a column head name their content,
  the setting itself where there is one. A name that needs a note to be understood is the
  wrong name.
- **The first state already answers.** It is realistic and the answer reads from it,
  because it is what the PDF and the preview show.
- **Operable while talking.** Large controls, values rounded to what a person would say, a
  way back to the first state, and the figure dragged directly when what changes is in it.
