---
description: "Read when a slide-JSON slide needs a hand-placed system or architecture diagram, or the shared slide-JSON parts around arch_diagram output — group types and their colours, box nodes, icon and text placement, and the fields a connector is built from. Diagram scale and routing are in visual-forms, the AWS boundary and its icons in aws-design"
tags: [composer-pptx]
---

Common components for architecture diagrams (borders, groups, arrows, scale, colors).

Shared components and rules used across architecture diagram patterns (simple / complex).

> **Building a diagram from connections (what-links-to-what)?** Prefer the
> nested-JSON layout engine — it auto-places icons and auto-routes orthogonal
> arrows, minimizing crossings/pierces. See
> [arch-layout-engine.md](arch-layout-engine.md). This file (arch-elements.md)
> covers the shared vocabulary — group colors/types, boundary & logo, box
> nodes, manual arrow geometry — used by both the engine and hand-placement.

---

## Core Principles

The four that hold for any drawn form — along a grid, symmetric where it branches, one spacing
value per kind of gap, hierarchy drawn rather than implied — are in `visual-forms`, which the
HTML composer and the style author reach too. What follows is what an architecture diagram in
slide JSON adds to them.

---

## Scale Design

How node size, spacing and branch offset follow the node count is in `visual-forms` — it is the
same on an HTML slide. Read it before choosing coordinates here.

---

## Drawing Area

```
Slide: 1920 x H px (H = slide height from slideSize; 1080 for 16:9, 1440 for 4:3)
Recommended area: x=60–1860, y=200–(H−180) (title_only layout)
```

---

## AWS Cloud Boundary

What the boundary and its logo look like, and where the logo sits, is in `aws-design`. In slide
JSON the boundary is one `shape` with `fill: "none"` and the weight and colour that guide
names, sized to the slide's margins; the logo is an `image` offset from the boundary's corner
by the border width.

```json
{
  "type": "image",
  "src": "icons:AWS-Cloud-logo_32",
  "x": 422,
  "y": 202,
  "width": 80,
  "labelPosition": "none"
}
```

---

## Groups

Use `arch-group` type to draw official-style groups in one element.

```json
{"type": "arch-group", "groupType": "vpc", "x": 360, "y": 412, "width": 278, "height": 140, "label": "VPC"}
```

### Predefined groupTypes

The colours below are the group type's own, not yours to choose. `aws-cloud` is the one that
follows the theme: the build draws it `#FFFFFF` on a dark slide and `#232F3E` on a light one.

| groupType | Color | dash | Icon | Label position |
|-----------|-------|------|------|----------------|
| aws-cloud | theme-aware | - | top-left (AWS logo) | top-left |
| region | #00A4A6 | sysDash | top-left | top-left |
| az | #00A4A6 | dash | none | center |
| vpc | #8C4FFF | - | top-left | top-left |
| private-subnet | #00A4A6 | - | top-left | top-left |
| public-subnet | #7AA116 | - | top-left | top-left |
| security-group | #DD344C | - | none | top-left |
| auto-scaling | #ED7100 | dash | center-top | center |
| account | #E7157B | - | top-left | top-left |
| corporate-datacenter | #7D8998 | - | top-left | top-left |
| server-contents | #7D8998 | - | top-left | top-left |
| ec2-instance | #ED7100 | - | top-left | top-left |
| spot-fleet | #ED7100 | - | top-left | top-left |
| ebs-container | #ED7100 | - | top-left | top-left |
| step-functions | #E7157B | - | top-left | top-left |
| iot-greengrass | #7AA116 | - | top-left | top-left |
| iot-greengrass-deployment | #7AA116 | - | top-left | top-left |
| generic | #7D8998 | - | none | center |
| generic-dashed | #7D8998 | dash | none | center |

### Service category group colors

See "AWS service category colors" in [aws-design.md](aws-design.md).

### Custom groupType

Create a group with category color and service icon:
```json
{"type": "arch-group", "groupType": "custom", "color": "#C925D1", "icon": "icons:Arch_Amazon-DynamoDB_48", "x": 100, "y": 200, "width": 300, "height": 200, "label": "DynamoDB"}
```

---

## Icons on Group Borders

Why a straddling icon needs a disc behind it, and how big, is in `aws-design`. The slide-JSON
form of it:

```json
{"type": "shape", "shape": "oval", "x": "[centred on the icon]", "y": "[centred on the icon]",
 "width": "[disc size]", "height": "[disc size]", "fill": "[slide background]", "line": "none"},
{"type": "image", "src": "icons:Res_Amazon-VPC_Internet-Gateway_48",
 "x": 1060, "y": 280, "width": "[icon size]", "height": "[icon size]"}
```

- Draw order is this format's: the oval must come earlier in the JSON than the image, because
  earlier is drawn below

---

## Arrows

### Basic rules

Routing and endpoints follow `visual-forms`. In slide JSON they are `x1`/`y1` on the source
icon's edge and `x2`/`y2` on the target's.

### Single arrow
```json
{
  "type": "line",
  "x1": 620,
  "y1": 540,
  "x2": 700,
  "y2": 540,
  "arrowEnd": "arrow"
}
```

### Branching arrows (one icon to multiple directions)

Branch offsets come from `visual-forms`' symmetry rule and its scale row; in coordinates that
is `icon center Y ∓ branch offset`.

The field fact this format adds, for the label clearance `visual-forms` asks you to keep:
`labelPosition: "bottom"` renders the icon's label in a band starting at `icon Y + icon size`,
so that band is what a downward branch has to clear. `labelPosition: "none"` leaves no band.

### Elbow arrows
```json
{
  "connectorType": "elbow",
  "width": "[horizontal distance]",
  "height": "[vertical distance (negative=up, positive=down)]",
  "arrowEnd": "arrow"
}
```

### Arrow types

| Pattern | connectorType | Use case |
|---------|---------------|----------|
| Straight | straight (default) | Between adjacent icons |
| L-shaped | elbow | Connecting to different row/column |
| Curved | curved | Complex paths |

**Constraints:**
- You SHOULD NOT use `curved` connector type because elbow handles most cases more cleanly

### Bidirectional communication
```json
{"type": "line", "x1": 500, "y1": 538, "x2": 600, "y2": 538, "arrowEnd": "arrow"},
{"type": "line", "x1": 600, "y1": 542, "x2": 500, "y2": 542, "arrowEnd": "arrow"}
```

---

## Text Placement

### Arrow labels

Placement follows `visual-forms`. In slide JSON: a `textbox` below the connector by the
clearance that guide gives, `align: "center"`, spanning the connector's x range.

```json
{"type": "line", "x1": 340, "y1": 540, "x2": 500, "y2": 540, "arrowEnd": "arrow"},
{"type": "textbox", "x": 340, "y": 555, "width": 160, "align": "center", "fontSize": 11, "text": "{{#8FA7C4:HTTPS}}"}
```

### Font size guide

| Usage | Size | Color |
|-------|------|-------|
| Group title | 12-14px | #8FA7C4 |
| Arrow label | 10-11px | #8FA7C4 |
| Icon label | auto (via labelPosition) | default |

---

## Color Design (dark theme)

The AWS Cloud boundary is `aws-design`'s, and the `arch-group` types bring their own colours.
What is left to set by hand on a dark slide:

| Usage | Color |
|-------|-------|
| Sub-group boundary | #5A6B7D |
| Sub-group background | #1A242F |
| Text (secondary) | #8FA7C4 |
| Arrows | default (#8FA7C4) |

---

## Checklist

The four rules every drawn form is judged against are in `visual-forms`, and the boundary and
logo conventions in `aws-design`. What this format adds to them:

- [ ] Icon size matches the node count's row in `visual-forms`
- [ ] Draw order puts a background disc before the icon it sits under
- [ ] Group `groupType` colours match the services they contain

---

## Box Node (text box)

Place elements without icons as text boxes. Used for C4 model, external systems, custom components, etc.

### Layout input

Use `box` instead of `icon`:

```json
{"id": "api", "box": {
  "label": "API Application",
  "sublabel": "Container: Node.js / Express",
  "description": "Handles API routing\nand authentication",
  "color": "#438DD5"
}}
```

Minimal (label only):
```json
{"id": "x", "box": {"title": "My Service"}}
```

### Fields

| Field | Required | Default | Description |
|-------|----------|---------|-------------|
| `label` | SHOULD | id value | Main name (bold) |
| `sublabel` | - | none | One-line supplementary info |
| `description` | - | none | Description text (`\n` for line breaks) |
| `color` | - | `#438DD5` | Base color for background and border |
| `width` | - | 240 | Width (px) |
| `height` | - | auto-calculated from text | Height (px) |
| `line` | - | same as color | Border color |

### Rendering

The layout engine expands box nodes into existing element types (colors switch with the `theme` arg / `--theme` flag):

- `rounded_rectangle`: semi-transparent background (opacity 0.18) + border + shadow "sm" + corner radius (0.07)
- `textbox`: sublabel (muted) → label (bold) → description (muted), with autofit

### Mixing icon + box

Icon nodes and box nodes can be freely mixed in the same layout:

```json
{
  "direction": "horizontal",
  "children": [
    {"id": "user", "icon": "icons:web_mobile_applications_dark", "label": "Users"},
    {"id": "api", "box": {"title": "API App", "sublabel": "Container", "color": "#438DD5"}},
    {"id": "db", "icon": "icons:Arch_Amazon-Aurora_48", "label": "Aurora"}
  ],
  "connections": [
    {"from": "user", "to": "api"},
    {"from": "api", "to": "db"}
  ]
}
```

---
**Updated**: 2026-03-20
