---
description: "Read when a slide shows AWS services — which asset source to search for a concept against a named service, which official service-category colour (or aws-light / aws-dark --cat token) to use, and how the AWS Cloud boundary, its logo and a boundary-straddling icon are drawn"
tags: [composer]
---

# AWS Design Guide

Design guide for AWS architecture diagrams and AWS service introduction slides.

## Icon selection

- General concepts → `search_assets(queries=["…"], kind_filter="icon")`
- Actual AWS services → `search_assets(queries=["…"], source_filter="aws")` to find the
  corresponding AWS icon

## AWS service category colors

Official colors for representing services by category. Used for group borders, card borders, section color-coding, etc.
The bundled `aws-light` / `aws-dark` styles carry the same values as `--cat-<category>` tokens (plus a per-background `--cat-<category>-tint` for filled areas) — when one of them is the deck's style, use the tokens rather than this table.

| Color | Code | Category |
|-------|------|----------|
| Purple | #8C4FFF | Analytics, Games, Networking Content Delivery, Serverless |
| Pink | #E7157B | Application Integration, Management & Governance |
| Green | #7AA116 | Cloud Financial Management, Internet of Things, Storage |
| Teal | #01A88D | Artificial Intelligence, End User Computing, Migration & Modernization |
| Orange | #ED7100 | Blockchain, Compute, Containers, Media Services, Quantum Technologies |
| Red | #DD344C | Business Applications, Contact Center, Front End Web & Mobile, Robotics, Security Identity & Compliance |
| Magenta | #C925D1 | Customer Enablement, Databases, Developer Tools, Satellite |

Take the category from the first of the match's `tags` (the folder the icon was taken from), then look up the color in this table.

## The AWS Cloud boundary

A diagram that shows what is inside AWS draws the boundary as an unfilled rectangle around it,
in the text colour at a 2px weight, inset by the slide's own margins. Its logo sits **flush
with the border**, offset from the boundary's corner by exactly the border width — a logo
floating a few pixels inside reads as a second, smaller container.

Group backgrounds inside it carry the hierarchy: if the nesting is not legible from the fills
alone, the fills are wrong, not the labels.

## An icon that straddles a boundary

An icon placed on a border — an Internet Gateway on the VPC edge, a gateway on the cloud
boundary — has the line running visibly through it. Put an opaque disc underneath, filled with
the slide's background colour, drawn before the icon so it sits below: slightly smaller than
the icon (72px icon, 66px disc) and concentric with it. The icon then reads as sitting *on*
the boundary rather than being crossed out by it.
