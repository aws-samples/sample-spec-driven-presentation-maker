---
description: "Slide transitions — the transition field, every effect's authorable option sets, Morph and cross-slide morphId pairing; read_guides([\"transition:push\"]) describes one effect's sets"
tags: [composer-pptx, orchestrator, translate]
---

# Slide transitions

How a slide enters, matching PowerPoint's Transitions tab. Load it only when `deck.json` has
`"transitions": {"enabled": true}` or a slide you were assigned already carries a `transition`
field. Object animations are a separate contract — `read_guides(["animations"])` — and so is
the judgement of whether to use motion at all: `read_guides(["animation-craft"])`.

A slide must carry its whole meaning with transitions off. The switch can be off at
generation time, and PDF export, print and every static preview render one frame per slide.

## Where a transition lives

Each slide's own JSON file, `slides/<slug>.json`:

```json
{
  "layout": "Title Only with Left Line",
  "placeholders": {"0": "Introduction"},
  "transition": { },
  "elements": [ ]
}
```

A `transition` describes how **its own slide enters**, which is how PowerPoint stores it.
Omitting it means that slide has no transition. PowerPoint's *Apply to All* is represented by
writing the same `transition` object into every slide file; it is not deck state.

`deck.json` carries one switch for this feature, `{"transitions": {"enabled": true}}`,
independent of the `animations` one. An absent switch means disabled. Generation accepts a
`transition_mode` override — `inherit | on | off`, on the public API, the CLI and both MCP
servers — which never rewrites `deck.json`; precedence is **caller override → deck switch →
`false`**. With it off, no `p:transition` is written at all and object and media timing are
untouched.

## The `transition` field

```json
{
  "transition": {
    "effect": "morph",
    "parameters": {"variant": "byObject"},
    "durationMs": 800,
    "advance": {"onClick": true, "afterMs": null},
    "sound": null
  }
}
```

| Field | Value |
|---|---|
| `effect` | A catalog effect slug from the table below. Required. |
| `parameters` | The effect's option set. Must be one of the sets the catalog records for that effect; anything else fails with the supported sets listed. Omit for the effect's default. |
| `durationMs` | Positive number of milliseconds. Omit to take the effect's own default. |
| `advance.onClick` | Boolean. `false` writes `advClick="0"` (advance only on time). |
| `advance.afterMs` | Non-negative milliseconds, or `null` for no timed advance. |
| `sound` | Must be `null`. See *Sound is refused*. |

## Effects and their option sets

Every row is authorable. `{}` is the effect's default option set; each further set is an
alternative value of `parameters`. Parameter names are the persisted option names.

| Effect | Option sets for `parameters` |
|---|---|
| `airplane` | `{}` |
| `blinds` | `{}`, `{"dir": "horz"}` |
| `box` | `{}` |
| `checker` | `{}`, `{"dir": "vert"}` |
| `clock` | `{}`, `{"spokes": "2"}`, `{"spokes": "3"}`, `{"spokes": "4"}`, `{"spokes": "8"}`, `{"spokes": "1", "reverse": "1"}` |
| `comb` | `{}`, `{"dir": "vert"}` |
| `conveyor` | `{}` |
| `cover` | `{}`, `{"dir": "d"}`, `{"dir": "ld"}`, `{"dir": "lu"}`, `{"dir": "r"}`, `{"dir": "rd"}`, `{"dir": "ru"}`, `{"dir": "u"}` |
| `crush` | `{}` |
| `cube` | `{}` |
| `curtains` | `{}` |
| `cut` | `{}`, `{"thruBlk": "1"}` |
| `diamond` | `{}` |
| `dissolve` | `{}` |
| `doors` | `{}` |
| `drape` | `{}` |
| `fade` | `{}`, `{"thruBlk": "1"}` |
| `fallOver` | `{}` |
| `ferris` | `{}` |
| `flash` | `{}` |
| `flip` | `{}` |
| `flythrough` | `{}` |
| `fracture` | `{}` |
| `gallery` | `{}` |
| `glitter` | `{}` |
| `honeycomb` | `{}` |
| `morph` | `{"variant": "byObject"}`, `{"variant": "byWord"}`, `{"variant": "byChar"}` |
| `newsflash` | `{}` |
| `orbit` | `{}` |
| `origami` | `{}` |
| `pageCurl` | `{}` |
| `pan` | `{}` |
| `peelOff` | `{}` |
| `plus` | `{}` |
| `prestige` | `{}` |
| `push` | `{}`, `{"dir": "d"}`, `{"dir": "l"}`, `{"dir": "r"}` |
| `random` | `{}` |
| `randomBar` | `{}`, `{"dir": "horz"}` |
| `reveal` | `{}` |
| `ripple` | `{}` |
| `rotate` | `{}` |
| `shape` | `{}` |
| `shred` | `{}` |
| `split` | `{}`, `{"dir": "in"}`, `{"dir": "in", "orient": "horz"}`, `{"dir": "out"}`, `{"dir": "out", "orient": "horz"}` |
| `strips` | `{}`, `{"dir": "lu"}`, `{"dir": "rd"}`, `{"dir": "ru"}` |
| `switch` | `{}` |
| `uncover` | `{}`, `{"dir": "d"}`, `{"dir": "ld"}`, `{"dir": "lu"}`, `{"dir": "r"}`, `{"dir": "rd"}`, `{"dir": "ru"}`, `{"dir": "u"}` |
| `vortex` | `{}` |
| `wedge` | `{}` |
| `wind` | `{}` |
| `window` | `{}` |
| `wipe` | `{}`, `{"dir": "d"}`, `{"dir": "r"}`, `{"dir": "u"}` |
| `zoom` | `{}` |

An option a PowerPoint menu offers but this table does not is not authorable: the writer
refuses it with the supported sets rather than writing the effect's default and dropping your
choice.

`read_guides(["transition:push"])` describes one effect's sets with its own defaults listed
separately — about 140 tokens against this whole guide — so reach for it when you need one
effect and not the catalog.

### `clock` reverse is selected by an element name

`clock` with `{"spokes": "1", "reverse": "1"}` is the only option set whose parameters are not
the attributes that get written. PowerPoint persists a reversed Clock as

```xml
<mc:AlternateContent>
  <mc:Choice Requires="p14"><p14:wheelReverse spokes="1"/></mc:Choice>
  <mc:Fallback><p:fade/></mc:Fallback>
</mc:AlternateContent>
```

so "reverse" is carried by the **element name**, and `p14:wheelReverse` has no `reverse`
attribute at all. Pass `reverse` anyway: it is how the value is selected, and the writer emits
the element with `spokes` alone. Reading the package back returns the same two parameters.
Every other effect selects by exactly the attributes it writes, and the catalog records the
difference per entry as `ooxml.selectorAttributes` beside `ooxml.attributes`, so nothing has
to special-case Clock by name.

## Morph

Morph is a transition on the **destination** slide plus object correspondence across the two
slides.

```json
// slides/pricing-1.json
{
  "elements": [{"type": "shape", "id": "card", "morphId": "pricing-card", "shape": "rounded_rectangle", "x": 200, "y": 300, "width": 400, "height": 200}]
}
```

```json
// slides/pricing-2.json
{
  "transition": {"effect": "morph", "parameters": {"variant": "byObject"}},
  "elements": [{"type": "shape", "id": "card", "morphId": "pricing-card", "shape": "rounded_rectangle", "x": 1200, "y": 300, "width": 500, "height": 400}]
}
```

- `variant` is required for `morph` and must be `byObject`, `byWord` or `byChar`. All three
  are authorable and all three survive import.
- `byObject` morphs whole shapes; `byWord` and `byChar` morph text at word and character
  granularity.
- Put the same `morphId` on both the source and the destination shape. Matched objects
  transform; unmatched objects cross-fade.
- The transition goes on the destination slide only. The source slide needs no `transition`.

### `morphId`

An element may declare a deck-wide `morphId`. Equal `morphId` values on adjacent slides make
PowerPoint's Morph match those two objects deterministically.

```json
{"type": "shape", "id": "card-1", "morphId": "pricing-card", "shape": "rounded_rectangle", "x": 100, "y": 200, "width": 400, "height": 200}
```

- Must match `^[A-Za-z][A-Za-z0-9._-]*$`, the same character rule as the element `id`, and be
  unique **within one slide**: two shapes on one slide cannot claim the same Morph identity.
- It is stored in the PowerPoint-preserved non-visual shape name convention, separately from
  `id`, and survives JSON → PPTX → JSON.
- Without `morphId`, matching is left to PowerPoint's own heuristics. sdpm does not invent a
  match.

### The orchestrator assigns morph identities before dispatch

Everything else on a slide is the slide's own business. A `morphId` is not: it only does
anything if the **adjacent** slide carries the same string, and that slide is a different file
— usually a different composer's file, written in parallel without reading yours. It is a
decision about a pair of slides, which means it belongs to whoever owns both, and two
composers cannot negotiate it after the fact. So when slides are split between composers, the
orchestrator assigns morph identities in the spec before dispatch.

An id that matches nothing is not a weak pairing, it is no pairing: PowerPoint falls back to
its own matching for that shape and nothing says so. The build warns instead —

```
slide 'pricing' elements[0].morphId 'pricing-card' pairs with nothing on slide 'detail',
so Morph will fall back to its own matching for this shape. Unpaired there: ['price-card']
```

— naming the near-miss on the other side, because a one-character divergence between two
authors is the failure this exists for. A `morphId` on a slide with no adjacent Morph
transition is reported too, for the same reason: it cannot do anything.

The warning is **skipped for a partial build** (`generate_pptx` with a slug subset), because
the neighbouring slide is not in that build at all and every id would read as unpaired. Verify
pairing on the full assembly, not from inside one composer's subset.

## Sound is refused

`sound` must stay `null`. A sound needs an audio part plus a package relationship the writer
does not create, so `transition.sound.effect` and `transition.sound.loopUntilNext` are
catalogued capability gaps, and the refusal names the key and the recorded gap. The shape is
still validated when present — `src` a safe workspace-relative path (no absolute path, no
URL, no `..` segment), `mediaType` starting with `audio/`, `loop` a boolean — so an authored
sound is refused by name rather than quietly ignored.

Import is the one asymmetry. It reads a transition sound semantically into `transition.sound`
and copies the audio part into the bundle, so regenerating such a deck fails with
`transition.sound.effect` until that gap closes; set `transition.sound` to `null` to
regenerate the deck without its sound. A slide whose `p:transition` carries `p:sndAc` and
cannot be read semantically is preserved raw instead, and reads back as `"transition": null`
with a `_rawTransition` reference beside it:

```json
"_rawTransition": {"sidecar": "animations/slide-003-transition.xml", "sha256": "…",
                   "manifest": "animations/manifest.json", "reason": "…"}
```

Do not hand-edit a sidecar and do not write `_rawTransition` yourself. To replace raw motion
with authorable motion, delete the raw reference and write `transition` instead — the two
cannot coexist on one slide. The import workflow's own guide has the bundle's side of this.

## Validation errors

All of these fail before a PPTX is reported as generated.

| What | Error |
|---|---|
| Invalid `transition_mode` value | Names the argument and `inherit`, `on`, `off`. |
| Unknown effect name | Lists the catalog's supported transition names. |
| Unsupported `parameters` | Lists the supported parameter sets for that effect. |
| Duplicate `morphId` on one slide | Lint diagnostic naming both JSON paths. |
| `sound` other than `null` | `CapabilityGapError` naming the catalog key and the recorded gap. |
| `transition` and `_rawTransition` on one slide | Lint failure, not a merge. |

## Related guides

- `read_guides(["animations"])` — object animations: sequences, presets, triggers, timing,
  builds, after-effects, and the deck's two motion switches.
- `read_guides(["animation-craft"])` — whether to use motion at all, and how much. This guide
  covers what is possible; that one covers what is worth doing.
- `slide-json-spec` — everything else about slide JSON.

An imported deck's transitions, and the raw closure a rebuilt deck must point at, belong to
the import workflow, not here.
