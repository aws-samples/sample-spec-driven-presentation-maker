---
description: "Read when a PPTX slide should show a result that follows values the audience names or wants to try — whether an htmlBlock is the right part, and how to build one whose answer reads from the figure. Experimental"
tags: [orchestrator, composer-pptx]
---

# Interactive figures

An interactive figure is an `htmlBlock` whose figure answers values changed in front of the
audience: their own numbers, a condition over a range, a choice between options. Its
element and HTML file are in `slide-json-html-block`; it is experimental, so tell the user
when you hand over a deck that has one.

This guide is the default. What the brief or the user asks for comes first.

## When it is the right part

A deck used live, where what the audience says changes what is shown, takes one: an
estimate worked out together, a sizing, a what-if in a review. When the states to show are
known and few, native slides show them, one slide or one `override` step each, and a PDF
keeps every one of them. A PDF keeps one picture of a block.

In the outline, `visual` says what can be changed and what the figure then shows; the
composer chooses the controls. How to operate it goes in the speaker notes.

## Building it

- **The figure is the answer.** It shows what the result is made of and what it is compared
  with: bars of its parts, two lines, a point where they cross. Numbers label the figure,
  and a difference is a length or an area between the two.
- **Two states side by side.** The values both states share are set apart from the values
  in which they differ, and the controls of the differing values carry the colour of the
  state they change. A value moves by amount; a button is for a choice that has no amount.
- **The working is shown.** The formula with the current values in it, one line for each
  part, and a part that does not apply this time shown as not applying.
- **Names say what a thing is.** A control, a heading and a column head name their content,
  the setting itself where there is one. A name that needs a note to be understood is the
  wrong name.
- **The first state already compares.** It is realistic and shows a difference worth
  reading, because it is what the PDF and the preview show.
- **Operable while talking.** Large controls, values rounded to what a person would say, a
  way back to the first state, and the figure dragged directly when what changes is in it.
