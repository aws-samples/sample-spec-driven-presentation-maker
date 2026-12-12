---
description: "Read when a PPTX slide has a part the audience's input or the presenter's operation changes, or motion native slides cannot show: the interactive element embeds HTML that runs in PowerPoint. Experimental"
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
every slide, a talk made to impress, motion as a block, a block that fills a slide with no
title, no block at all.

A block earns its place where what the audience says changes what is shown: an estimate
worked out with a customer, a discovery conversation, a design review, a deck sent out for
people to try. Answering the audience's own number, or comparing conditions over a range,
needs a block.

A talk follows a set path, and its deck is shared as a PDF, where a block is one still.
There, motion that placing and moving shapes in order can show is built with native slides,
one `override` slide for each step. A block is for the motion those cannot show: motion
that is computed, that has more moving things than can be placed one by one, or that
changes with a choice, a value or the presenter's hand. Fixed texts to switch between, as
tabs do, go in columns, a table or one slide each, where all of them are seen at once and
a PDF, a search and a translation keep them. Buttons that set a block's inputs to a
starting point the audience then moves from belong in the block.

In the outline, `visual` says what can be moved and what that gives; the composer chooses
the controls. How to operate it goes in the notes.

The block holds what moves, what is operated and what changes with it, and it shows its
current inputs and its result at all times: the picture PowerPoint retakes when the deck is
saved is then the record of where a session ended. What reads the same in every state is
slide text, written and placed as on the deck's other slides: always the title and the line
under it, and a takeaway, a caption, a source, a formula and what it assumes. As slide text,
PowerPoint edits and finds them and sdpm measures, spell-checks and translates them;
translating a deck means translating each block's HTML file too. So the block gets a box
below those two lines, beside the text that stays and clear of every other shape. "The
whole slide" in an outline means all of what is below them.

## What a block can do

It is a browser page. Choose and combine what the subject needs, listed here or not:

- Input: press, slide, drag the figure itself, type a number.
- Drawing: every frame, on a canvas or in SVG, many things moving at once.
- Computing: a formula, a simulation.
- Viewpoint: a space with depth to move into, turn and follow.
- Time: play, stop, step back, change speed.

Answer every operation at once. The look and the pace of motion come from the deck's style.
To hand a result out, put a "Select all" button beside it with a ⌘C / Ctrl+C hint.

## The element

```json
{"type": "interactive", "src": "includes/latency.html",
 "x": 120, "y": 280, "width": 1080, "height": 670, "alt": "Delay by segment length, adjustable"}
```

- `src`: the HTML file, in `includes/`.
- `x`, `y`, `width`, `height`: the box in px. Left out, the block fills the slide; such a
  slide goes on a layout without a title.
- `stageWidth`, `stageHeight`: the size the HTML is laid out at, when it is not the box's.
  Left out, it is the box's. In PowerPoint a block can be moved and resized and its ratio
  changed; PowerPoint scales the stage into the new box, and the hand-edit diff brings back
  that box and these two together, so the HTML stays as it was laid out.
- `poster`: a PNG or JPEG of the deck, shown where the block cannot run. Left out, the build
  takes the picture from the block's first state, in Chrome or Edge.
- `alt`: what the block shows.
- Put it among the slide's own `elements`.

## The HTML file

One root element, the stage, holding its `<style>` and `<script>`. The stage keeps its size
in px, the box's or `stageWidth` × `stageHeight`, whatever size PowerPoint gives the view:
lay it out in px from its own corner. The example shows the contract, not what to build.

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
- `block.width`, `block.height`: the stage's size in px. Size everything from these.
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

- **Everything a block uses is in its file**: data in the script, deck files, `data-libs`.
- **Pointer only.** The arrow keys always change slides. Tab moves focus into the block.
- **In a deck sdpm builds, the picture is the block's first state**, so that state reads on
  its own: a field a control fills starts filled. Once someone operates a block in
  PowerPoint and saves, PowerPoint retakes the picture in the state it was left in.
- **A result leaves a block when the presenter selects it and copies.** Writing to the
  clipboard, a download, a new window and a `mailto:` link do nothing, and storage is empty
  again when the file is reopened: the block starts over (PowerPoint for Mac, 2026-12-12).
  While the file is open a block keeps its state.
- **On Mac and iPad a block is drawn above everything else on its slide.** On Mac it is
  operated in the slide show, and presenter view shows it without taking input. In
  PowerPoint Live in Teams each attendee operates their own copy and sees only that one.
  PowerPoint for Windows or Mac older than the latest Current Channel or Monthly Enterprise
  Channel release may show only the picture.

## What the build says

Warnings name the slide and the file (`page03(latency) includes/latency.html: …`) and say
what to change. A block whose file is missing, outside the deck or not one root element is
left out (`MISSING from the slide`). The build runs a block once, to take its picture, and
reports what it did then: a script error, a load from outside, a dialog. `measure_slides`
and the preview show the picture in the block's place and nothing of what is in it.
