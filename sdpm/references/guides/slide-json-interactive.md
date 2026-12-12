---
description: "Read when a PPTX slide has a part that moves or is operated: the interactive element embeds HTML that runs in PowerPoint. Experimental"
tags: [composer-pptx, orchestrator, translate]
---

# Slide JSON Interactive

An `interactive` element is a block of HTML that runs on a PPTX slide, in the slide show and
in PowerPoint's editor. Where it cannot run, a picture of it shows instead: iPhone and
Android, a PDF, a print, and sdpm's previews and measurements.

**Experimental.** The form was read from files PowerPoint's *Create interactive slide*
feature made; Microsoft has not published it, and it may stop running, leaving the picture.
Decks built this way ran in PowerPoint for the web (2026-12-10) and for Mac (2026-12-11);
Windows, iPad and a build on the AWS stack were not tried. Tell the user both when you hand
over a deck that has one.

## When to use one, and what goes in it

This section is the default. What the brief or the user asks for comes first: a block on
every slide, a deck made to impress, a block that fills a slide with no title, no block
because the deck is read as a PDF.

Make a block when you can say in a phrase what moving or touching it gives: a difference
that shows, a mechanism seen working, a space understood by moving through it, an answer
for the audience's own number. When all it gives is other content in the same place, lay
that content out in columns or a table. In the outline, `visual` says what can be moved and
what that gives; the composer chooses the controls. How to operate it goes in the notes.

The block holds what moves, what is operated and what changes with it. What reads the same
in every state is slide text, written and placed as on the deck's other slides: always the
title and the line under it, and a takeaway, a caption, a source, a formula and what it
assumes. Text in a block cannot be edited or found in PowerPoint and is not measured,
spell-checked or translated by sdpm; translating a deck means translating each block's HTML
file too. So the block gets a box below those two lines, beside the text that stays, and
nothing overlaps it. "The whole slide" in an outline means all of what is below them.

## What a block can do

It is a browser page. Choose and combine what the subject needs, listed here or not:

- Input: press, slide, drag the figure itself, type a number.
- Drawing: every frame, on a canvas or in SVG, many things moving at once.
- Computing: a formula, a simulation.
- Viewpoint: a space with depth to move into, turn and follow.
- Time: play, stop, step back, change speed.

Answer every operation at once. The look and the pace of motion come from the deck's style.

## The element

```json
{"type": "interactive", "src": "includes/latency.html",
 "x": 120, "y": 280, "width": 1080, "height": 670, "alt": "Delay by segment length, adjustable"}
```

- `src`: the HTML file, in `includes/`.
- `x`, `y`, `width`, `height`: the box in px. Left out, the block fills the slide; such a
  slide goes on a layout without a title. `width` × `height` is also the stage's size: a
  block can be moved and resized in PowerPoint, and when the hand-edit diff brings back a
  new size, lay the block out again for it or keep the old one.
- `poster`: a PNG or JPEG of the deck, shown where the block cannot run. Left out, the build
  takes the picture from the block's first state, in Chrome or Edge.
- `alt`: what the block shows.
- Not inside a `group`.

## The HTML file

One root element, the stage, holding its `<style>` and `<script>`. The stage is `width` ×
`height` px whatever size PowerPoint gives the view: lay it out in px from the box's corner.
The example shows the contract, not what to build.

```html
<div class="stage">
  <canvas></canvas>
  <style>canvas { position: absolute; inset: 0; width: 100%; height: 100%; touch-action: none; }</style>
  <script>
    var canvas = stage.querySelector("canvas"), pen = canvas.getContext("2d");
    canvas.width = block.width * block.ratio;
    canvas.height = block.height * block.ratio;
    pen.scale(block.ratio, block.ratio);
    var seconds = 4, at = 1, turn = 0;

    function draw() {
      pen.clearRect(0, 0, block.width, block.height);
      pen.fillStyle = getComputedStyle(stage).getPropertyValue("--sdpm-theme-accent1");
      pen.fillRect(80 + (block.width - 196) * at, block.height / 2 - 18, 36, 36);
    }
    function run() {
      var mine = ++turn, start = performance.now();
      (function step(now) {
        if (mine !== turn) return;
        at = Math.min(1, (now - start) / (seconds * 1000));
        draw();
        if (at < 1) requestAnimationFrame(step);
      })(start);
    }
    canvas.addEventListener("pointermove", function (e) {
      if (!e.buttons) return;
      var box = canvas.getBoundingClientRect();
      seconds = 1 + 9 * (e.clientX - box.left) / box.width;
      run();
    });
    block.onShow(function () { if (!block.still) run(); });
    draw();
  </script>
</div>
```

- `stage`: the root element, in every script. Variables are local to the script.
- `block.width`, `block.height`: the stage's size in px. Size from these, never `innerWidth`.
- `block.ratio`: multiply a canvas's `width` and `height` by it and scale the context by it.
- `block.still`: true while the picture is taken. Draw the first state finished and unmoving.
- `block.onShow(fn)`: runs when the block starts and when it comes back on screen, until
  somebody has operated it. Start an opening movement here: a block runs for minutes before
  its slide is shown, and what plays at load is over before anyone sees it.
- Colours and fonts: `--sdpm-theme-<role>` (`text`, `background`, `accent1`–`accent6`),
  `--sdpm-font`, and the `:root` tokens of `specs/art-direction.html`.
- Libraries: `data-libs="echarts d3"` on the stage (about 1.1 MB and 280 KB in the block).
- Deck files: an image, stylesheet, script or `@font-face` font named by a deck-relative path
  goes into the document whole. Subset a font, and use one whose licence allows embedding.

A file that starts with `<!doctype html>` or `<html>` is used exactly as written, with none
of the above, and the build warns. Write a fragment. An imported block is such a document,
already named by its slide inside the bundle: keep both paths when you copy the slide.

## What PowerPoint does

- **Nothing loads from outside**: no URL, CDN or web font, so data goes in the script. No
  `eval`, `new Function` or `<iframe>`; a block that added a frame was replaced by an error.
- **Pointer only.** The arrow keys always change slides. Tab moves focus into the block.
- **The picture is the block's first state**, so that state reads on its own: a field a
  control fills starts filled. Once someone operates a block in PowerPoint and saves,
  PowerPoint retakes the picture in the state it was left in.
- **On Mac and iPad a block is drawn above everything else on its slide.** On Mac it cannot
  be operated in presenter view. In PowerPoint Live in Teams each attendee operates their
  own copy and does not see the presenter's. Older builds may show only the picture.
- A block keeps its state while the file is open and starts over when it is reopened.

## What the build says

Warnings name the slide and the file (`page03(latency) includes/latency.html: …`) and say
what to change. A block whose file is missing, outside the deck or not one root element is
left out (`MISSING from the slide`). The build runs a block once, to take its picture, and
reports what it did then: a script error, a load from outside, a dialog. `measure_slides`
and the preview show the picture in the block's place and nothing of what is in it.
