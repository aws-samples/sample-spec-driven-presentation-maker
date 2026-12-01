---
description: "Read when a slide-JSON slide needs a hand-placed system or architecture diagram, or the shared parts around arch_diagram output — groups and their colours, the AWS boundary and logo, box nodes, icon placement, scale and manual arrow geometry"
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

```json
{
  "type": "shape",
  "shape": "rectangle",
  "x": "[left margin]",
  "y": "[top margin]",
  "width": "[right edge - left margin]",
  "height": "[bottom edge - top margin]",
  "fill": "none",
  "line": "#FFFFFF",
  "lineWidth": 2
}
```

### Logo placement
```
Logo position = boundary position + border width
Example: boundary(420, 200) + border 2px → logo(422, 202)
```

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

| groupType | Color | dash | Icon | Label position |
|-----------|-------|------|------|----------------|
| aws-cloud | #FFFFFF | - | top-left (AWS logo) | top-left |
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
{"type": "shape", "shape": "oval", "x": 1063, "y": 283, "width": 66, "height": 66, "fill": "#000000", "line": "none"},
{"type": "image", "src": "icons:Res_Amazon-VPC_Internet-Gateway_48", "x": 1060, "y": 280, "width": 72, "height": 72}
```

- Make the oval slightly smaller than the icon (icon 72 → oval 66), centered
- Set fill to match the slide background (dark: `#000000`)
- Draw order: oval → image (earlier in JSON = drawn below)

---

## Arrows

### Basic rules

Orthogonal only, edge to edge, stopping just short of the target: `visual-forms`. In slide JSON
that means `x1`/`y1` on the source icon's right or bottom edge and `x2`/`y2` a few px before
the target's left or top edge.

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

Symmetric from the centre (`visual-forms`):
```
Up arrow Y = icon center Y - branch width
Down arrow Y = icon center Y + branch width
```

**⚠️ Avoiding label overlap**:
When using `labelPosition: "bottom"`, a label is placed below the icon.
Set branching arrow start Y to avoid the label area.

```
Icon bottom = icon Y + icon size
Label area = icon bottom to icon bottom + ~30px
```

**Recommended patterns**:
1. **No label (labelPosition: "none")**: arrows can start freely from icon center
2. **With label (labelPosition: "bottom")**: horizontal arrows start from icon center Y (above the label)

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

Beside the line, not on it (`visual-forms`). In slide JSON: a `textbox` at the connector's
`y1 + 10–15`, `align: "center"`, spanning the connector's x range.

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

| Usage | Color |
|-------|-------|
| AWS Cloud boundary | #FFFFFF |
| Sub-group boundary | #5A6B7D |
| Sub-group background | #1A242F |
| Text (secondary) | #8FA7C4 |
| Arrows | default (#8FA7C4) |

---

## Checklist

The four rules every drawn form is judged against are in `visual-forms`, and the boundary and
logo conventions in `aws-design`. What this format adds to them:

- [ ] Icon size matches the node count's row in `visual-forms`
- [ ] Branching arrows clear the icon labels (`labelPosition: "bottom"` puts one below)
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
