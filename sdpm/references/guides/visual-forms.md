---
description: "Read when choosing or drawing a visual form, in either deck format — when to draw instead of write, icon use and sizing, the geometry of flow, cycle, hub, hierarchy, matrix, timeline, progress and other forms, and the four rules any drawn form is judged against"
tags: [composer, style]
---

# Visual forms

A slide is seen before it is read. When the content has a shape — steps, a loop, parts of a
whole, a centre and its satellites, a trade-off between two axes, a change from one state to
another, a quantity — draw that shape; keep sentences for claims that are sentences (a quote,
a takeaway). A card holding a paragraph is still text. Build each form from the style's
components (its node, connector, icon and marker treatment) with its tokens; the recipes below
give only the geometry. Everything the style's rules forbid stays forbidden; everything else
the content calls for may be drawn, at the style's density.

**Icons.** `search_assets("keyword")` → `"src": "assets:<source>/<name>"`. An icon stands for a
concept next to a short label (1–4 words): a list of concepts becomes icon + label rows, a card
gets an icon at its head, a node carries one; a single large icon may also be a slide's hero.
How it sits is the style's `icon`: a bare glyph, or on a shape behind it (the icon's colour
contrasting with that fill), in the text colour or colour-coded by category. Setting that colour
is the format's — `iconColor` on the image element in slide JSON, CSS `fill` on the `<svg>` in
an HTML deck or a style's samples. One icon family per deck: a general pack for concepts, and
`aws` for AWS services, which are multi-colour and so take no colour of yours and nothing drawn
behind them. Size is relative: beside a line of text, 1.5–2 × its
line height; at the head of a card or node, 25–35 % of its shorter side; as a hero, large enough
to own its area. Icons in a row share one size and one baseline.

**Recipes** — N items in a region (`rx`, `ry`, `rw`, `rh`); rectangular node size
`w × h`, circle diameter `s`, gap `g`. The geometry is the form's and holds in either deck
format; the element and preset names in it are slide JSON's (`slide-json-elements` for the
fields, `slide-json-effects` for the rest). An HTML deck builds the same geometry in HTML and
SVG — see `slide-html-spec`.

| Form | Use for | Geometry |
|---|---|---|
| flow | 3–6 ordered steps | Nodes in one `grid` row. Connector per pair: `line` from `(x_i + w, cy)` to `(x_{i+1}, cy)`, `arrowEnd`. Chevron row instead: `chevron` shapes (first may be `pentagon`), `x_{i+1} = x_i + w − notch + g`. |
| cycle | stages that repeat | Centre `(cx, cy)`, radius `r`; node `i` at `θ = −90° + 360°·i/N`: `x = cx + r·cosθ − s/2`, `y = cy + r·sinθ − s/2`. Clockwise connector: `arc` box `(cx−r, cy−r, 2r, 2r)`, `adjustments: [start, sweep]`, `arrowEnd`; shorten each sweep to clear the nodes. Or use a `block_arc` ring with markers at `ring_center_r`. |
| hub | a centre and 3–8 satellites | Satellites on the cycle geometry. Spoke: `line` from `c + R_c·u` to `p − R_s·u`, `u` the unit vector centre → satellite. No arrows unless the direction is the point. |
| hierarchy | parent → children, org, breakdown | One row per level from `grid`; `line` `connectorType: "elbow"`, `elbowStart: "vertical"` from the parent's bottom centre to each child's top centre. |
| matrix | two criteria, 2×2 | Two `line` axes crossing at the region centre, `arrowEnd`; axis names at the ends; quadrant names in the corners; items as markers at `(rx + tx·rw, ry + (1 − ty)·rh)`. |
| spectrum | one criterion, positions on it | One `line` with `arrowStart` + `arrowEnd`, pole labels at both ends, items as markers at `x = x0 + t·len`. |
| timeline | dated events | Baseline `line`; `oval` markers on it; date on one side, label on the other; alternate sides when labels are long. |
| stack | layers built on each other (architecture, maturity) | Full-width bands in one column from `grid`, bottom layer first in meaning; one icon + name at each band's left, what it adds on the right; the band the slide is about in the selected treatment. |
| funnel / pyramid | narrowing stages, layers | Stacked trapezoids. Pyramid: narrow at the top, widths growing downward. Funnel: widths shrinking downward. Either way the labels stay upright — in slide JSON that needs care, see `slide-json-elements`. |
| brace | several items → one conclusion | `right_brace` spanning the items' height; the conclusion beside it, centred on the brace. |
| progress | a share or completion | Ring: `donut` track `adjustments: [t]` + `block_arc` `[270, "N%", t]` on the same box, figure centred. Bar: track `rectangle` + filled rectangle of width `w·p`. |
| isotype | a count of things | One single-colour icon repeated on a grid; the counted share in the accent colour, the rest muted. |
| before-after | a change of state | Two panels, the after panel in the style's `selected` treatment, an `arrow_right` (or connector) between them. |
| icon + label rows | a list of concepts | One `grid` row per concept; icon beside its 1–4 word label. Keep one source, size, baseline and token-driven colour; size the visible glyph to 1.5–2 × label line height. |
| big number | one figure carries the claim | The style's `metric` component: figure at metric scale, unit smaller, one comparator line. |

Quantities with more than one series or period are a chart, and exact values to compare across
rows are a table. Which chart, and how to keep it readable, is `chart-choice`; a table's
treatment is `design-rules`. The fields are the format's: `slide-json-media` and `table` for
slide JSON, `slide-html-scripts` and table markup for HTML.

**Four rules under all of them**, and a diagram is judged against them whatever drew it:

- **Along a grid.** Nothing sits at a coordinate it arrived at by chance. Items on one row
  share a y; items in one column share an x.
- **Symmetric where it branches.** Arrows leaving one source spread evenly either side of it.
- **One spacing value per kind of gap.** Two gaps that mean the same thing are the same size;
  a different size reads as a different relationship, whether you meant one or not.
- **Hierarchy drawn, not implied.** What contains what is shown by containing it — a group, a
  band, a boundary — never by proximity alone.

**Scale by how much is in the diagram**, on the shared 1920-wide canvas. More nodes means
smaller nodes, not a denser crowd of the same ones.

| Nodes | Node size | Node spacing | Branch offset |
|---|---|---|---|
| 3-5 | 120px | 200px | ±15px |
| 6-10 | 100px | 160px | ±12px |
| 11-15 | 80px | 120px | ±10px |
| 16+ | 60px | 100px | ±8px |

The ratios are what matter if a diagram falls between rows: spacing ≈ node × 1.6-2.0, branch
offset ≈ node × 0.1-0.15, label ≈ node × 0.1 (not below 10px, not above 14px).

**In a form laid out on rows and columns** — a flow, a hierarchy, a stack, an architecture
diagram — **route connectors horizontally and vertically, never diagonally.** A diagonal there
reads as a different kind of relationship than the orthogonal ones around it, whether you meant
one or not. A radial form is the opposite case: a hub's spokes and a cycle's arcs *are* its
geometry, and straightening them destroys the form. Either way, start and end a connector at
the nodes' facing edges, stopping just short of the target so the arrowhead reads against the
node rather than touching it.

**A connector's label goes beside the line, not on it** — below a horizontal connector, about
10-15px clear of it. On the line it overlaps the stroke and both become unreadable. Where
nodes carry labels under them, a branch leaving downward collides with the label before it
collides with anything else: check that pair specifically.

Checks: connectors end at a node's edge, never its centre or inside its label; labels clear the
connectors and each other; nodes within one form share one size; the form fills its region
rather than sitting small in the middle of it.
