---
description: "Read when a PPTX slide has a part the presenter operates: the interactive element embeds HTML that runs in PowerPoint. Experimental"
tags: [composer-pptx, orchestrator, translate]
---

# Slide JSON Interactive

An `interactive` element is a block of HTML that runs on a PPTX slide: the presenter clicks,
drags and types in it during the slide show, and in PowerPoint's editor. PowerPoint draws it
in a web view of its own. A reader that has none shows a picture of the block's first state
in its place: iPhone and Android, a PDF, a print, and the previews and measurements sdpm
makes.

**Experimental.** The block is written the way PowerPoint's own *Create interactive slide*
feature writes it, read from files it made; Microsoft has not published that form. A deck
built this way opened and ran in PowerPoint for the web (2026-12-10). PowerPoint for
Windows, Mac and iPad are said by Microsoft to run such blocks and were not tried. Tell the
user both when you hand over a deck that has one.

## When it is the right element

When operating the figure is the point: the audience asks "what if", and the answer is a
state of the same figure. A sequence that only plays is not this (use `override` slides).
Everything else on the slide stays native — the title, the takeaway, the source — because
what is inside a block cannot be edited in PowerPoint, is not found by its search, and is
not measured, spell-checked or translated by sdpm. Translating a deck means translating the
text in each block's HTML file as well.

Use the whole slide for the block unless the slide needs native text beside it. Microsoft
describes blocks as made for the full slide; on Mac and iPad a block is drawn above
everything else on its slide, so nothing may overlap it.

In the outline, `visual` names the control and what it changes on screen. How to operate
it, and what the presenter says while doing so, goes in the speaker notes.

## The element

```json
{"type": "interactive", "src": "includes/latency.html"}
```

```json
{"type": "interactive", "src": "includes/latency.html",
 "x": 960, "y": 200, "width": 880, "height": 660,
 "poster": "images/latency.png", "alt": "Delay by segment length, adjustable"}
```

- `src`: the block's HTML file, relative to the deck folder. Put it in `includes/`.
- `x`, `y`, `width`, `height`: px, as for any element. Left out, the block fills the slide.
- `poster`: a PNG or JPEG shown where the block cannot run. Left out, the build takes the
  picture itself from the block's first state, in Chrome or Edge.
- `alt`: what the block shows, for a screen reader.
- Not inside a `group`.

## The HTML file

One root element, the stage, with its `<style>` and `<script>` inside it:

```html
<div class="stage" data-libs="echarts">
  <div class="chart"></div>
  <button class="more">+10 ms</button>
  <style>
    .stage { padding: 72px 96px; }
    .chart { position: absolute; left: 96px; top: 220px; width: 1728px; height: 700px; }
    .more  { font: inherit; font-size: 28px; color: var(--sdpm-theme-accent1); }
  </style>
  <script>
    var chart = echarts.init(stage.querySelector(".chart"), null, { renderer: "svg" });
    function draw(ms) { chart.setOption({ animation: !block.still /* … */ }); }
    stage.querySelector(".more").addEventListener("click", function () { draw(10); });
    draw(0);
  </script>
</div>
```

The stage is `width` × `height` px, whatever size PowerPoint gives the view: lay it out in px
as you would the slide (the full slide is 1920 wide). The build makes the file into one
self-contained document, and gives it:

- **`stage`** — the root element, in every script. Find elements with
  `stage.querySelector(…)`; variables are local to the script.
- **`block.width`, `block.height`** — the stage's size in px.
- **`block.still`** — true while the picture is taken. Draw the first state complete and
  unmoving then, as `Reveal.isPrintView()` does in an HTML deck.
- **`block.onShow(fn)`** — `fn` runs when the block starts and again when it comes on
  screen after a pause, until somebody has operated it. Start an opening movement here.
- **`block.ratio`** — multiply a `<canvas>`'s `width` and `height` by it and scale the
  context by it. It never falls below 1.
- **Colours and fonts** — `--sdpm-theme-<role>` for the slide's theme colours
  (`text`, `background`, `accent1` … `accent6`), `--sdpm-font` for the deck's fonts, and the
  style's own `:root` tokens from `specs/art-direction.html`. The stage starts in
  `--sdpm-font` and `--sdpm-theme-text`, on `--sdpm-theme-background`.
- **Libraries** — `data-libs="echarts d3"` on the stage (globals `echarts`, `d3`), the ones
  an HTML deck bundles. ECharts adds about 1.1 MB to the block, D3 about 280 KB.
- **Deck files** — an image, a stylesheet or a script the file names by a deck-relative
  path goes into the document. An `@font-face` rule that names a font file of the deck
  loads; the file goes in whole, so give it only the characters the block uses and only a
  font whose licence allows embedding.

A file that starts with `<!doctype html>` or `<html>` is a complete document instead and is
used exactly as written, with none of the above and no check by the build of what it loads:
the build warns that it is one. Write a fragment. An import writes blocks as complete
documents: the bundle's slide already names the block's document and its picture inside
the bundle (`attachments/imports/…/deck/includes/…`), so an imported block is rebuilt
unchanged and needs no browser. Keep both paths as they are when you copy the slide.

## What PowerPoint does with a block

Each line is something a browser tab does not do. The first four were measured in
PowerPoint for the web (2026-12-10); the last three are Microsoft's own description.

- **Nothing loads from outside.** A `fetch`, an image and a script from another host were
  each refused, so no URL, CDN or web font: data goes in the script. The build holds a
  fragment to the same rule while it takes the picture and reports each attempt as a
  warning; it refuses `eval` and `new Function` there as well, so do not use them.
- **An `<iframe>` ends the block.** A block that added one was replaced by an error text.
- **A block is running before its slide is shown**, sometimes for minutes, in a view
  0 px wide, and nothing tells it when the slide appears. Whatever plays once at load has
  finished before anyone sees it: start it in `block.onShow`, or from a control.
- **The view is not the block's size.** A full-slide block was laid out about 800 px wide
  and scaled up. Size from `block.width` / `block.height`, never from `innerWidth`; a
  canvas without `block.ratio` is drawn small and stretched.
- **The arrow keys belong to PowerPoint** and always change slides. Operate with the
  pointer; Tab moves focus into the block.
- **The first state is the picture** in a PDF, a print and sdpm's preview, so it must read
  on its own: a field a control fills starts with content.
- **A block keeps its state** while the file is open, and starts over when it is reopened.

## What the build says

Warnings name the slide and the file: `page03(latency) includes/latency.html: …`. A file
that is missing, is outside the deck folder or is not one root element leaves the block out
(`MISSING from the slide`). A shape with content that shares the block's place is named: a
block and what overlaps it hide one another, so a title does not go on a slide the block
fills.

Taking the picture is the one time the build runs the block, so what it did then comes back
as well, and the block still goes in: `JS error: …` (a load from outside among them), a
dialog it opened, a frame it holds. A script that never returns is given up on after 15 s
and not tried again until the file changes. Without Chrome or Edge and without a `poster`
the block goes in over an empty picture, and the warning says so. `measure_slides` and the
preview go through LibreOffice, which shows the picture in the block's place: they tell you
where the block sits and what its first state looks like, and nothing about what is in it.
