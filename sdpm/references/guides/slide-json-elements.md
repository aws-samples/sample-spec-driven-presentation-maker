---
description: "Slide JSON elements — fields of textbox, shape, line, image, include and group, alt text, text sizing, labeled shapes, and slide override (inheritance)"
tags: [composer-pptx, translate]
---

# Slide JSON Elements

The common element types of `slides/<slug>.json` `elements`, and how a slide inherits another
slide's elements (the slide format core is `slide-json-spec`). Image treatments, QR codes, code blocks, freeform and video are in
`slide-json-media`; charts are in `slide-json-chart`; effects in `slide-json-effects`; a part that input or operation changes in `slide-json-interactive`.

## Slide Override (inheritance)

```json
{"id": "base", "layout": "Title Only with Left Line", "placeholders": {"0": "Agenda"}, "elements": [...]}
{"override": "base", "layout": "Title Only with Left Line", "placeholders": {"0": "Agenda - Section 1"}, "elements": [...]}
```

Note: `notes` omitted for brevity.

- Derived slides inherit the base's `elements`; derived `elements` are drawn on top
- `placeholders`/`notes`/`layout` are NOT inherited
- Chain inheritance is supported (A → B → C)

**Use cases:**
- **Agenda highlight**: Base has all items; derived overlays the current section with a highlight-colored shape
- **Progressive disclosure**: Build an architecture diagram step by step; each derived slide adds one element
- **Step highlight**: Base has all steps in muted color; derived emphasizes only the current step
- **Repeating frame**: Shared frame for customer case studies etc. where only the content changes
- Actively use override for progressive disclosure, highlight, and agenda patterns

## include
Expands an external JSON file's elements array. Draw order is controlled by position within elements.
```json
{"type": "include", "src": "arch/payment-elements.json"}
```
- `src`: path to a JSON file containing an elements array (relative to the deck folder)
- Expanded elements are inserted at the include's position (drawn above preceding elements)
- Can use `arch_diagram(...)` output directly
- Multiple includes can be placed

## textbox
```json
{
  "type": "textbox",
  "x": 58, "y": 216, "width": 1804, "height": 120,
  "align": "left|center|right",
  "fontSize": 18,
  "text": "Text",
  "fill": "#FF9900",
  "opacity": 0.5,
  "line": "#232F3E",
  "lineWidth": 2,
  "rotation": 45,
  "autoWidth": false,
  "fontFamily": "Lucida Console",
  "marginLeft": 14, "marginTop": 7, "marginRight": 14, "marginBottom": 7,
  "verticalAlign": "top|middle|bottom",
  "textGradient": {"angle": 0, "stops": [{"position": 0, "color": "#..."}, {"position": 1, "color": "#..."}]}
}
```

- `height`: **Required**. Text that overflows the box is detected and warned — adjust layout or content to fit
  - Height guide: 1 line = `fontSize × 3.5`, multiple lines = `lines × fontSize × 2.7` (varies with afterSpace etc.)
- `fontFamily`: the font for Latin letters and digits in this box (omit for the deck's
  `fonts.halfwidth`). CJK text keeps `fonts.fullwidth`; `{{eafont=…}}` names another
- `marginTop`: textboxes keep PowerPoint's default top inset (7), so the visual top of the text sits below `y`. Set `marginTop: 0` when the text's top edge must align exactly with `y` (or with a neighbouring shape)
- Code blocks with syntax highlighting: `code_to_slide` (`slide-json-media`)

**Height per font size** (measured values, including line spacing):

| fontSize | 1 line | 2 lines | 3 lines | Use case |
|----------|--------|---------|---------|----------|
| 12pt | 35px | 70px | 105px | Annotation |
| 16pt | 45px | 90px | 135px | Supplementary |
| 20pt | 50px | 100px | 150px | Body |
| 24pt | 60px | 120px | 180px | Main |
| 28pt | 70px | 140px | 210px | Heading |
| 32pt | 80px | 160px | 240px | Large heading |

**Width guide**: fullwidth px = `fontSize ÷ ptPerPx × char count`, halfwidth = half that.
  `ptPerPx` is in `deck.json` `slideSize.ptPerPx` (16:9 = 0.5 → ×2, 4:3 = 0.375 → ×2.67)
- `autoWidth`, `wrap`, and `\n`: wrapping and explicit breaks are in `slide-json-spec`'s
  **Where a line breaks**
- `line`: border color. Omit or `"none"` for no border
- `lineWidth`: border thickness (pt, default 1)
- `lineOpacity`: border opacity (default 1.0)
- `margin*`: px (same 1920-wide canvas basis as other coordinates)
- `verticalAlign`: `top`, `middle`, `bottom` (default: top for textbox)

**A flipped shape flips its text.** `flipV` on a shape flips what `text` draws, so a funnel
built from trapezoids gets upside-down labels. Omit `text` on the flipped shape and put an
upright centred `textbox` over it, inset slightly from the shape's box.

**Bullets / numbered lists**:
```json
{"type": "textbox", "paragraphs": [
  {"text": "Item 1", "list": {"type": "disc"}},
  {"text": "Step 1", "list": {"type": "arabicPeriod"}}
]}
```

- `spaceAfter`: space after paragraph (hundredths of a point. 800 = 8pt). Works in textbox `paragraphs` and shape `items`
```json
{"text": "Item 1", "list": {"type": "disc"}, "spaceAfter": 800}
```
- `list.level`: paragraph level (0=top, 1=sub, 2=sub-sub). For nested lists
```json
{"text": "Sub-item", "list": {"type": "disc", "level": 1}}
```
- `lineSpacingPct`: line spacing (percent × 1000. 120000 = 120%)
```json
{"text": "1.2x line spacing", "lineSpacingPct": 120000}
```
- `lineSpacingPt`: fixed line spacing in pt, as at element level. It wins over `lineSpacingPct` when both are set, and a paragraph's own spacing wins over the element's
```json
{"text": "24pt line spacing", "lineSpacingPt": 24}
```

## table

`"type": "table"` — CSS-style cascade styling with `style`, `columnStyles`, `cellOverrides`.
- Call `read_guides(["table"])` for structure, cascade, CSS properties, and styled samples.

## image
```json
{
  "type": "image",
  "src": "assets:aws/Arch_AWS-Lambda_48",
  "x": 192, "y": 324, "width": 154, "height": 154,
  "rotation": 0,
  "label": "Lambda",
  "labelPosition": "bottom|right|none",
  "labelSize": 11,
  "link": "https://..."
}
```

- `src`: `assets:SOURCE/NAME`, `icons:NAME` (backward compatible), `qr:URL`, file path, relative path
- `height`: omit to maintain aspect ratio
- `fit`: `"contain"` (default) | `"cover"` | `"stretch"` — controls sizing when both width and height are specified
  - `contain`: maintain aspect ratio, fit within the box, centered (may leave even gaps on two sides)
  - `cover`: maintain aspect ratio, fill the box (excess is cropped via PowerPoint trim)
  - `stretch`: ignore aspect ratio, fill the box exactly
- `labelSize`: default 11
- `iconColor`: (optional) change SVG icon color. Single-color SVGs only (multi-color icons are ignored)
- Masks, crops, colour treatments and QR codes: `slide-json-media`; shadow, glow and soft edge: `slide-json-effects`

## alt and decorative (any element)

What owes an accessible name, and what counts as decorative, is in `verify` — it is the same
in either deck format. The fields that carry it here:

- `alt`: alt text — what a screen reader says for the element and what PowerPoint's
  Accessibility Checker looks for. On an image with a `label`, it describes the picture; the
  label stays its own text
- `decorative`: `true` for an element that is purely visual; screen
  readers skip it and the checker accepts it without alt text
- On a `group`, they describe the whole figure; each child keeps its own

## shape
```json
{
  "type": "shape",
  "shape": "rectangle|rounded_rectangle|oval|circle|arrow_right|arrow_left|arrow_up|arrow_down|arrow_circular|arrow_left_right|arrow_up_down|arrow_curved_right|arrow_curved_left|arrow_curved_up|arrow_curved_down|arrow_circular_left|arrow_circular_left_right|triangle|diamond|pentagon|regular_pentagon|hexagon|cross|trapezoid|parallelogram|chevron|donut|arc|block_arc|chord|pie|pie_wedge|cloud|lightning_bolt|star_5_point|no_symbol|callout_rectangle|callout_rounded_rectangle|callout_oval|flowchart_process|flowchart_decision|flowchart_terminator|left_brace|right_brace|left_bracket|right_bracket|cylinder|math_not_equal|folded_corner",
  "x": 192, "y": 216, "width": 576, "height": 162,
  "fill": "#FF9900",
  "opacity": 0.0-1.0,
  "gradient": {"angle": 90, "stops": [{"position": 0, "color": "#...", "opacity": 1.0}, {"position": 1, "color": "#..."}]},
  "line": "#232F3E",
  "lineWidth": 2,
  "lineGradient": {"angle": 90, "stops": [...]},
  "lineOpacity": 0.5,
  "dashStyle": "solid|dash|dot|dash_dot|long_dash|square_dot",
  "adjustments": [0.06],
  "rotation": 0,
  "flipH": false,
  "flipV": false,
  "text": "Label",
  "paragraphs": [{"text": "Title", "fontSize": 24, "align": "center"}, {"text": "Body", "list": {"type": "disc"}}],
  "fontSize": 14,
  "fontColor": "#FFFFFF",
  "align": "left|center|right",
  "verticalAlign": "top|middle|bottom",
  "textDirection": "vert270",
  "items": ["Bullet 1", "Bullet 2"],
  "arrowStart": "arrow|triangle|stealth|oval|diamond|none",
  "arrowEnd": "arrow|triangle|stealth|oval|diamond|none",
  "link": "https://..."
}
```

- `shape`: a name from the list above, or **any other OOXML preset name** (`heart`, `cube`, `round2SameRect`, …), which is written straight into the geometry. `adjustments` works on these too, where the preset has handles
- `opacity`: fill opacity (default 1.0)
- `line`: border color. Omit or `"none"` for no border
- `lineWidth`: border thickness (pt, default 1)
- `flipH`/`flipV`: horizontal/vertical flip (default false)
- `patternFill`: pattern fill `{"pattern": "dkDnDiag|ltHorz|ltVert|dkHorz|dkVert|smGrid|lgGrid|dnDiag|upDiag|...", "fgColor": "#...", "bgColor": "#..."}`
- `imageFill`: a picture as the surface — `{"src": "images/wall.png", "fit": "stretch|tile"}`, `stretch` by default. Use it to give a surface a material (a roof, water, a wall) while the shape keeps its own `line`, `text` and effects; an `image` element cannot, and a `freeform`'s path reaches a picture only this way. `src` resolves exactly like an `image`'s (`icons:`, `assets:`, or deck-relative), PNG/JPEG only, and it replaces `fill`
- `lineCap`: `flat` (default) / `round` / `square` — how a stroke ends. A thick stroke ends square unless you say `round`, which is what makes a pipe, a cable or a trail read as one continuous object instead of cut off. Also on `freeform` and `line`
- `lineJoin`: `round` / `bevel` / `miter` — how a corner turns. `round` for anything drawn to look continuous. Also on `freeform` and `line`
- `textWarp`: text along a curve, `{"preset": "textArchUp"}`; also on `textbox` and `freeform`. `preset` is an OOXML WordArt name (`textArchUp`, `textCircle`, `textWave1`, …); on its own it takes the preset's default. `{"preset": "...", "adjustments": [0.5]}` sets the preset's own geometry guides, each written as `value × 100000` in that guide's unit, so a usable value differs in scale per preset and comes from the preview. The frame gets no autofit and `measure` ignores the warp. On a filled `shape` the preview draws the text without the fill, so put warped text in its own `textbox` over the shape — and a `textbox` is also the only one that comes back as `textWarp` on import: a warped `shape` or `freeform` is kept whole as `rawShape`, since a run's gradient, pattern, effects, underline fill and typefaces are not read back on those paths
- `adjustments`: adjustment handle values (corner radius for rounded_rectangle, etc.)
- `verticalAlign`: `top`, `middle`, `bottom` (default: middle for shape)
- `rotation`: rotation angle (degrees, clockwise). Base orientation at 0° differs per shape: `arrow_right` points right, `triangle` points up — a right-pointing triangle is `"shape": "triangle", "rotation": 90`
- `gradient.angle`: gradient angle, clockwise from right. 0°=left→right, 90°=top→bottom, 180°=right→left, 270°=bottom→top. Same convention as block_arc/pie shapes
- `gradient.type`: `linear` (default, the one `angle` applies to) or a path gradient that ignores it — `circle` (radial), `rect`, `shape`. `fillToRect` places the first stop; each side is an inset from that edge in 1/1000 %, an omitted side is 0, and all four at 50000 centres it. `tileRect` takes the same keys. Optional `flip` (`x|y|xy`), `rotWithShape` (default true), `scaled: false` (keep a linear angle geometric). Sphere shading: `{"type": "circle", "fillToRect": {"l": 50000, "t": 50000, "r": 50000, "b": 50000}, "stops": [...]}`
- `sendToBack`: render this element BEHIND template placeholders (title/subtitle). Elements normally stack in array order, all in front of placeholders — use this on full-bleed decorative shapes/images that must not cover the title. Works on any element type
- `circle`: alias for oval. Squared using min(width, height)
- `arrow_circular` / `arrow_circular_left` / `arrow_circular_left_right`: arc arrows for cycle diagrams
- `arrow_curved_*`: thick curved arrows
- `chevron`: for process flows
- `donut`: adjustments=[hole size (default: 0.25)]
- `block_arc`: adjustments=[start angle, sweep, thickness (default: 0.25), clockwise (default: true)]. Sweep is degrees or "N%" string (e.g. "73%"). 0°=right(3 o'clock), 90°=bottom(6), 180°=left(9), 270°=top(12). Progress circle example: donut (background) + block_arc [270, "73%", 0.15]. **thickness** = ring width as a ratio of the diameter (bbox width). Effective range 0–0.5 (values >0.5 are clamped). Given `r = width/2`: thickness = `ring_width / (2r)`, ring_width = `2r × thickness`, inner_r = `r × (1 − 2×thickness)`, ring_center_r = `r × (1 − thickness)`. Use ring_center_r when placing elements on the ring (e.g. direction markers in a cycle diagram).
- `arc`: adjustments=[start angle, sweep, clockwise (default: true)]. Line arc. Sweep is degrees or "N%"
- `pie`: adjustments=[start angle, end angle]. Sector shape
- `chord`: adjustments=[start angle, end angle]. Chord shape (arc closed by a straight line)
- `pie_wedge`: fixed 90° sector
- `callout_*`: callout shapes
- `flowchart_*`: flowchart shapes

### Labeled shapes — use `text`, never overlay a textbox

When a shape needs a label, put the label in the shape's own `text` (or
`paragraphs` / `items`) property. **Do NOT** add a separate `textbox` element
on top of the shape with the same bounding box.

**The one exception** is a shape carrying a transform that would transform its text with it —
`flipV` on a funnel's trapezoids being the case that comes up. There the shape's own `text`
arrives upside down, so omit it and use the inset upright `textbox` described under **A
flipped shape flips its text** above. Inset is what makes it legal: the warning below detects
a textbox sharing the shape's bounding box, and this one deliberately does not.

**Wrong** — two elements stacked at the same coordinates:
```json
{"type": "shape", "shape": "rounded_rectangle",
 "x": 100, "y": 200, "width": 200, "height": 100, "fill": "#0066CC"}
{"type": "textbox",
 "x": 100, "y": 200, "width": 200, "height": 100,
 "text": "Service A", "fontSize": 20,
 "align": "center", "verticalAlign": "middle"}
```

**Right** — single shape with `text`:
```json
{"type": "shape", "shape": "rounded_rectangle",
 "x": 100, "y": 200, "width": 200, "height": 100, "fill": "#0066CC",
 "text": "Service A", "fontSize": 20,
 "align": "center", "verticalAlign": "middle"}
```

Why: the two elements wrap independently — if widths drift the textbox
collides with the shape edge; both must be moved together for any layout
change; and the shape's `measure` overflow check does not see the textbox.
Build emits an "Overlay textbox detected" warning when this anti-pattern
is found, but you should not produce it in the first place.

## line
```json
{
  "type": "line",
  "x1": 192, "y1": 324, "x2": 576, "y2": 324,
  "color": "#8FA7C4",
  "lineWidth": 1.25,
  "dashStyle": "solid|dash|dot|dash_dot|long_dash|square_dot",
  "connectorType": "straight|elbow|curved",
  "elbowStart": "horizontal|vertical",
  "preset": "bentConnector3",
  "adjustments": [0.5],
  "arrowStart": "arrow|triangle|stealth|oval|diamond|none",
  "arrowEnd": "arrow|triangle|stealth|oval|diamond|none",
  "arrowStartWidth": "sm|med|lg", "arrowStartLength": "sm|med|lg",
  "arrowEndWidth": "sm|med|lg", "arrowEndLength": "sm|med|lg",
  "lineGradient": {"angle": 0, "stops": [...]}
}
```

- `arrow*Width` / `arrow*Length`: arrowhead size relative to the line width, `med` when omitted. Worth setting on a thick line, where `med` reads as a blunt tip
- `preset`: connector preset name (e.g. `bentConnector3`, `bentConnector4`, `bentConnector5`)
- `adjustments`: elbow/curved connector waypoints (0–1 ratio array). Auto-selects bentConnector3/4/5 by count
- `elbowStart`: first segment direction for elbow connectors. `"horizontal"` (default, H-V-H) or `"vertical"` (V-H-V)

**Polyline** (3+ point path):
```json
{
  "type": "line",
  "points": [[100, 200], [300, 200], [300, 400], [500, 400]],
  "color": "#FF9900",
  "lineWidth": 2,
  "arrowEnd": "triangle"
}
```

- `x1`/`y1`: start point, `x2`/`y2`: end point. Direction is implicit — (x1,y1) to (x2,y2)
- Lines carry no text: `text` on a line is ignored. Label a line with a separate `textbox` placed beside or over it
- `elbowStart`: first segment direction for elbow connectors. `"horizontal"` (default, H-V-H) or `"vertical"` (V-H-V)

## group
```json
{
  "type": "group",
  "elements": [{"type": "shape", ...}, {"type": "textbox", ...}]
}
```
- Written as one PowerPoint group: the figure moves and resizes as one object
- Children take any element type (`shape`, `textbox`, `image`, `line`, `freeform`, `chart`, `table`, `video`, `arch-group`, nested `group`) at slide coordinates
- `alt` / `decorative` on the group describe the whole figure

## Placeholder (for user editing)

```json
{
  "type": "shape", "shape": "rectangle",
  "fill": "#F0F0F0", "line": "#CCCCCC",
  "text": "{{#888888:<Insert screenshot here>}}"
}
```
