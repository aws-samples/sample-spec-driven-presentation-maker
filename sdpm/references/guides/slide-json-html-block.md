---
description: "Read when writing an htmlBlock element on a PPTX slide — its keys, the HTML file and what the build gives it, where it goes on the slide, and what PowerPoint does with it. Experimental"
tags: [composer-pptx, translate]
---

# Slide JSON HTML block

An `htmlBlock` element is a block of HTML that runs on a PPTX slide, in the slide show and
in PowerPoint's editor. Where it cannot run, a picture of it shows instead: iPhone and
Android, a PDF, a print, and sdpm's previews and measurements. What a block is for and how
to make one that reads are in `interactive-figures` and `animated-figures`.

**Experimental.** The form was read from files PowerPoint's *Create interactive slide*
feature made; Microsoft has not published it, and it may stop running, leaving the picture.
Decks built this way ran in PowerPoint for the web (2026-12-10) and for Mac (2026-12-11);
Windows, iPad and a build on the AWS stack were not tried. Tell the user both when you hand
over a deck that has one.

## On the slide

A block is one part of a slide, and only the part that has to be HTML: what changes when a
control moves or as the motion runs, the controls themselves, and the names that point at
places in it. Every part that reads the same in every state is a native slide part,
written and placed as on the deck's other slides: the title and the line under it, the
takeaway, a heading over a group of controls, a sentence of explanation, a fixed diagram or
legend, an assumption and a source. PowerPoint edits and finds them, and sdpm measures,
spell-checks and translates them. Translating a deck means translating each block's HTML
file too.

The block's box is only as large as what has to be HTML. It draws no cards, panels or
frames, and its ground is the slide's background colour, so it reads as part of the slide.
Put it on a slide with a plain background, clear of every other shape: PowerPoint draws the
block above everything on the slide and paints it opaque.

## The element

```json
{"type": "htmlBlock", "src": "includes/latency.html",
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
  `--sdpm-font`, and the `:root` tokens of `specs/art-direction.html`. Text drawn on a canvas
  takes its font from `getComputedStyle(stage).fontFamily`.
- Libraries: `data-libs` on the stage names what the block takes, any of `echarts` (about
  1.1 MB in the block), `d3` (280 KB) and `world` (62 KB): the land of the world at 1:110m,
  as GeoJSON in `world.land`, for a D3 projection, with no country borders.
- CSS: 3D transforms, transitions and animations, custom properties registered with
  `@property` (they transition like any length or number) and same-document View
  Transitions all run in PowerPoint for Mac. The picture is taken once every transition, and
  every animation that ends, has finished. A figure built with 3D transforms follows
  `slide-json-html-block-3d`.
- Deck files: an image, stylesheet, script or `@font-face` font named by a deck-relative path
  goes into the document whole. Subset a font, and use one whose licence allows embedding.

A file that starts with `<!doctype html>` or `<html>` is used exactly as written, with none
of the above, and the build warns. Write a fragment. An imported block is such a document,
already named by its slide inside the bundle: keep both paths when you copy the slide.

## What PowerPoint does

- **Everything a block uses is in its file**: data in the script, deck files, `data-libs`.
- **Pointer, wheel and pinch.** In PowerPoint for Mac a click, a drag, a double-click and
  the wheel reach the block, and the wheel does not change slides; a trackpad pinch arrives
  as WebKit's `gesturestart` / `gesturechange` / `gestureend` events, whose `scale` is the
  pinch (2026-12-15). The arrow keys always change slides. Tab moves focus into the block.
- **In a deck sdpm builds, the picture is the block's first state**, so that state reads on
  its own: a field a control fills starts filled. Once someone operates a block in
  PowerPoint and saves, PowerPoint retakes the picture in the state it was left in.
- **A block starts over when the file is reopened**, and keeps its state while it is open.
  Nothing it holds leaves it but by the presenter selecting text and copying it: the
  clipboard, a download, a new window and storage do not reach outside (PowerPoint for Mac,
  2026-12-12).
- **The ground is opaque.** A transparent background shows white (PowerPoint for Mac,
  2026-12-13), which is why the build paints the slide's background colour.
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
