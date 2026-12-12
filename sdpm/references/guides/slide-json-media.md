---
description: "Read when a slide-JSON slide uses an image treatment, a QR code, a code block or video. It locates the chart and freeform elements; their fields are in slide-json-chart and freeform"
tags: [composer-pptx, translate]
---

# Slide JSON Media

Elements and image options beyond the common ones in `slide-json-elements`.

## image — treatments

Non-SVG images only.

```json
{
  "type": "image",
  "src": "profile.png",
  "x": 192, "y": 216, "width": 600, "height": 400,
  "mask": "circle|rounded_rectangle|hexagon|diamond|triangle|pentagon|star_5_point|heart|trapezoid",
  "maskAdjustments": [0.15],
  "crop": {"left": 10, "top": 5, "right": 10, "bottom": 5},
  "brightness": 20,
  "contrast": 10,
  "saturation": -100
}
```
- `mask`: clip image to a shape. For circular profile photos, decorative hexagons, etc. **Omit for screenshots and web images** — display them as plain rectangles by default.
- `maskAdjustments`: corner radius for rounded_rectangle, etc. (0–1)
- `crop`: trim the image (% per side, cutting inward)
- `brightness`: brightness adjustment (-100–100, 0=no change)
- `contrast`: contrast adjustment (-100–100, 0=no change)
- `saturation`: -100=monochrome (other values are not applied)
- `duotone`: two-color conversion `["#dark", "#light"]`. For brand-colored photo treatments
- shadow/glow/softEdge also apply to images (`slide-json-effects`)

## image — QR codes

`src: "qr:URL"`:

```json
{
  "type": "image",
  "src": "qr:https://example.com",
  "x": 1600, "y": 800, "width": 200, "height": 200,
  "color": "#FF9900",
  "gradient": {"angle": 0, "stops": [{"position": 0, "color": "#FF9900"}, {"position": 1, "color": "#FFFFFF"}]}
}
```
- Generates an SVG QR code with round dots, rounded finders, and transparent background
- `color`: dot color (omit for theme-aware default: dark→white, light→black)
- `gradient`: gradient specification (overrides `color`)
- `width`/`height`: default 200px

**QR code use cases**:
- Share URLs with the audience on the spot (demos, hands-on labs, docs)
- Improve survey/feedback form response rates
- Replace long URLs that would clutter the slide as text

## code blocks

Generate an include with the contract call:

```text
code_to_slide(deck_id="{deck_dir}", code="<source>", name="code",
              language="python", x=480, y=100, width=500, height=200)
```

It writes the file and returns `include_path`. Put **that** on the slide, verbatim:

```json
{
  "elements": [
    {"type": "include", "src": "includes/code.json"}
  ]
}
```

An `include`'s `src` is relative to the deck folder, so the bare file name names nothing and
the code block is simply absent from the built slide. `slide-json-elements` has the `include`
element itself.

The call takes `language` (python, typescript, go, java, yaml, json, …; default python),
`theme` (`dark` or `light`, default dark), and `x` / `y` / `width` / `height` in px. Nothing
else: the font size and the language label are not adjustable here.

Height includes the language label (22px). Code body height is `height - 22`.

## chart

Native PPTX charts: `read_guides(["slide-json-chart"])`

## freeform
```json
{
  "type": "freeform",
  "x": 192, "y": 216, "width": 576, "height": 162,
  "fill": "none",
  "line": "#FFFFFF",
  "lineWidth": 3,
  "path": [
    {"cmd": "M", "x": 0, "y": 162},
    {"cmd": "C", "pts": [[100, 162], [100, 80], [200, 80]]},
    {"cmd": "L", "x": 576, "y": 0},
    {"cmd": "Z"}
  ]
}
```

A shape whose outline you write yourself, for a curve or a profile no preset gives you.

`read_guides(["freeform"])` before you write one: the coordinate system, the command set, the
control points, multiple paths and fill mode, the arrow heads, the text inside, and what the
shape supports of the usual fill, line and effect fields are all there, and the example above
is not enough to write a second one from.

## video

```json
{
  "type": "video",
  "src": "demo.mp4",
  "poster": "demo-poster.png",
  "x": 100, "y": 200, "width": 800, "height": 450
}
```

- `src`: video file path (mp4, avi, wmv, mov)
- `poster`: poster frame image (optional)
