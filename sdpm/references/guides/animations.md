---
description: "Object animations — sequences, the authorable preset names per category, effect options, triggers, timing, builds and behaviors; read_guides([\"effect:\"]) names every effect and \"effect:<name>\" describes one"
tags: [composer-pptx, orchestrator, translate]
---

# Object animations

The canonical contract for object animations — PowerPoint's Animation Pane. Load it only when
`deck.json` has `"animations": {"enabled": true}` or a slide you were assigned already carries
an `animations` field; with neither, nothing here applies, because a still deck is the default
and stays the default. Slide transitions are a separate contract,
`read_guides(["transitions"])`, and whether to animate at all is
`read_guides(["animation-craft"])`.

## Rule — look at the storyboard before calling an animated deck finished

A requirement, not a preference. Not replaceable by the ordinary preview, which draws every
element where it is authored — so an animated slide looks finished in it no matter what the
build order does.

```python
from sdpm.api import storyboard
storyboard(deck_dir, output_dir=f"{deck_dir}/storyboard")
```

It renders one PNG per click and returns a manifest — the elements on and off screen per
frame, plus a note for anything a still frame cannot show — written beside the PNGs. It comes
from the same catalog the writer uses, so it finds authoring mistakes, not fidelity.

**Frame 0** shows anything that has no entrance and the **last frame** is the resting state
most people actually read. What a still cannot tell you is named per frame, so silence is not
mistaken for "nothing happens": an emphasis that returns to where it started (`pulse`,
`colorPulse`, `teeter`, `spin`, `growShrink`) looks identical in every frame, and a dim is
indicated by recolouring rather than reproduced. `read_guides(["animation-craft"])` has what
to look for and the defects this has caught.

## Rule — the slide must carry its whole meaning with motion off

Also a requirement; `read_guides(["animation-craft"])` has the reason. No claim, number,
label, caveat, source or instruction may exist **only** in an animated state. The switch can
be off at generation time, and PDF export, print and every static preview render one frame per
slide. Progressive disclosure that must survive statically is a job for `override` slides: one
slide per build step, each complete on its own.

## Deck switches

`deck.json` carries two switches and nothing else about motion:
`{"animations": {"enabled": false}, "transitions": {"enabled": false}}`.

- Both are optional and an absent switch means disabled, so a deck written before this feature
  existed builds exactly as it did before. `enabled` must be a boolean, and neither object
  accepts any other key.
- `animations.enabled` and `transitions.enabled` are independent: transitions on with
  animations off is a normal configuration, and so is the reverse.
- A new PPTX import writes each switch from the content it detected. Hand-edit sync keeps a
  switch the user set explicitly and derives only a missing one.

Generation accepts an independent override per feature, `inherit | on | off`, on the public
API, the CLI and both MCP servers; precedence is **caller override → deck switch → `false`**
and no override rewrites `deck.json`. With `animations` off, no object-animation timing is
written, semantic or raw; timing needed for supported media playback still is, so a video
keeps playing.

Each slide's motion lives in that slide's own JSON file, `slides/<slug>.json`, as an
`animations` field beside `layout`, `placeholders`, `notes` and `elements`. There is no
deck-wide timeline.

## Target identity

Every animatable target needs a slide-local `id`. Put it on the element (or on the
placeholder's object form) that produces the shape:

```json
{"type": "shape", "id": "details-button", "shape": "rounded_rectangle", "x": 100, "y": 200, "width": 300, "height": 90, "text": "Details"}
```

```json
"placeholders": {"0": {"text": "Introduction", "id": "title"}}
```

- `id` must match `^[A-Za-z][A-Za-z0-9._-]*$` and be unique within the slide **after**
  `include` and `override` expansion. A duplicate is a lint error naming both paths. The same
  `id` may be reused on different slides.
- `include` entries carry no identity themselves; the elements they expand to do. Identity is
  stored in non-visual shape metadata, never in your accessibility title or description.
- An element inside a `group` takes an `id` like any other, at any depth, and an effect
  targets it apart from its group. An `id` on the group targets the group as one object.
- An animation naming an unknown `id` is a build error naming the slide, the sequence, the
  effect and the target. Generation fails before a PPTX is reported.

A deck-wide `morphId` is a different field with a different owner —
`read_guides(["transitions"])`.

## `animations`

```json
{
  "animations": {
    "mainSequence": [
      {
        "id": "show-title",
        "target": {"element": "title"},
        "preset": {"category": "entrance", "effect": "fade"},
        "start": {"type": "onPageClick", "delayMs": 0},
        "timing": {"durationMs": 500},
        "afterEffect": {"type": "none"},
        "sound": null
      }
    ],
    "interactiveSequences": [
      {"id": "details-sequence",
       "trigger": {"type": "onShapeClick", "target": "details-button"},
       "effects": []}
    ]
  }
}
```

- `mainSequence` is PowerPoint's main timeline. `interactiveSequences` is one entry per
  trigger shape, each holding its own `effects` array. Both are arrays and **array order is
  effect order**.
- Every effect needs an `id` matching `^[A-Za-z][A-Za-z0-9._-]*$`, unique across the whole
  slide (main and interactive sequences share one ID space). It is what diff and reordering
  compare, and it survives generation, a PowerPoint open/save, import and regeneration —
  written into a PowerPoint-preserved extension, and derived from the effect's position and
  target when that extension is gone.
- `animations` and the internal `_rawTiming` are mutually exclusive on one slide; a slide
  carrying both fails lint rather than applying both.

### One effect

| Field | Value |
|---|---|
| `id` | Required stable effect ID. |
| `target.element` | Required. The logical `id` of the shape to animate. |
| `target.paragraphRange` | Optional `{"start": 0, "end": 2}` — animate a paragraph range of the target's text instead of the whole shape. |
| `preset` | `{"category", "effect"}` from the preset table. Exactly one of `preset` or `behaviors` per effect. |
| `behaviors` | The advanced form: an explicit list of PowerPoint behavior primitives. See below. |
| `start` | `{"type", "delayMs", "target"}`. See *Triggers*. |
| `timing` | See *Timing*. |
| `afterEffect` | `{"type": "none"}` (the default), `"hide"`, `"hideOnNextClick"` or `"dim"`. A `dim` may carry `"color": "#RRGGBB"`. |
| `sound` | Must be `null`. Refused — see *Not authorable today*. |
| `text` | Paragraph/word/character build options. See *Builds*. |
| `chart.build` | Chart build. See *Builds*. |
| `smartArt.build` | Refused — see *Not authorable today*. |

### Presets

`preset.category` is `entrance`, `emphasis`, `exit`, `motionPath`, `media` or `custom`, and
`preset.effect` a catalog effect name. Only these are authorable today:

| Category | Authorable effects |
|---|---|
| `entrance` | `appear`, `basicSwivel`, `basicZoom`, `blinds`, `boomerang`, `bounce`, `centerRevolve`, `checkerboard`, `credits`, `curveUp`, `dissolveIn`, `drop`, `expand`, `fade`, `flip`, `float`, `floatIn`, `flyIn`, `growTurn`, `peekIn`, `pinwheel`, `randomBars`, `riseUp`, `shape`, `spinner`, `spiralIn`, `split`, `stretch`, `strips`, `swivel`, `wedge`, `wheel`, `whip`, `wipe`, `zoom` |
| `exit` | `basicSwivel`, `basicZoom`, `blinds`, `boomerang`, `bounce`, `centerRevolve`, `checkerboard`, `collapse`, `contract`, `credits`, `curveDown`, `disappear`, `dissolveOut`, `drop`, `fade`, `flip`, `float`, `floatOut`, `flyOut`, `peekOut`, `pinwheel`, `randomBars`, `shape`, `shrinkTurn`, `sinkDown`, `spinner`, `spiralOut`, `split`, `stretchy`, `strips`, `swivel`, `wedge`, `wheel`, `whip`, `wipe`, `zoom` |
| `emphasis` | `blink`, `boldFlash`, `boldReveal`, `brushColor`, `colorPulse`, `complementaryColor`, `complementaryColor2`, `contrastingColor`, `darken`, `desaturate`, `fillColor`, `fontColor`, `growShrink`, `growWithColor`, `lighten`, `lineColor`, `objectColor`, `pulse`, `shimmer`, `spin`, `teeter`, `transparency`, `underline`, `wave` |
| `motionPath` | `arcs`, `bounce`, `invertedShape`, `lines`, `loops`, `shapes`, `specialCurve`, `specialShape`, `spiral`, `star`, `turns`, `waves` |
| `media` | `mediaPlay` |
| `custom` | none ever |

That is the whole Animations ribbon, minus the four Path Animation entries drawn on the canvas
(Draw Curve, Freeform, Line, Scribble), which have no fixed geometry to write. A custom motion
path is written as a `motion` behavior rather than as a `custom` preset.

### Asking the catalog about an effect

A name does not say what moves, so the catalog answers from the measured behaviours.
`read_guides(["animation-craft"])` covers how to choose; these are the calls:

| Call | Answer |
|---|---|
| `read_guides(["effect:"])` | every effect name, grouped by what it actually changes. About 500 tokens. |
| `read_guides(["effect:flyIn"])` | one effect in full — its category, every behaviour it writes with keyframes and durations, and each option with its default. About 300 tokens. |
| `read_guides(["category:entrance"])` | a whole category, about 17,700 characters. Only when choosing among a category you do not know. |

Answers come back under `described[...]`, and a name without one of those three prefixes is
read as a guide name, so one call can take both a guide and a lookup. Where a name is
authorable in more than one category, `effect:bounce` returns all of them and
`effect:entrance.bounce` just the one.

Two fields in that answer are instructions rather than description. `durationMs: null` means
the effect has no duration to set, so passing `timing.durationMs` for it is refused rather
than rounded. `optionsNote` means its two settings were each measured with the other at its
default, so asking for both is refused rather than composed.

### `preset` and `behaviors` are not interchangeable

Exactly one of them per effect. A `preset` writes bytes PowerPoint was measured producing,
carries a `presetID` so PowerPoint names the effect in its own UI, and comes back as the same
JSON on import. A `behaviors` list also round-trips byte-for-byte, but carries no `presetID`:
PowerPoint plays it without naming the effect, and its Effect Options do not apply. Which to
reach for is a judgement — `read_guides(["animation-craft"])`.

Two behavior spellings normalise rather than survive, because the package does not carry the
difference: a colour comes back as six digits with no leading `#`, and a `command` plus
`value` comes back split at the bracket however it was written.

### `preset.options` — the effect's own settings

33 of the effects above carry a setting of their own, the one PowerPoint shows under
**Animations ▸ Effect Options**, and `preset.options` names it:

```json
{"preset": {"category": "entrance", "effect": "flyIn", "options": {"direction": "fromRight"}}}
{"preset": {"category": "emphasis", "effect": "spin",  "options": {"amount": "twoSpins"}}}
```

The settings are `direction`, `amount`, `zoom`, `spokes`, `shapes` and `vanishingPoint`. Omit
`options` to get the effect's default; a value that *is* the default reads back without
`options`, which is the same JSON it was written from.

**The values are per effect.** Fly In's `fromRight` and Stretch's `fromRight` are different
measurements, so there is no global list of directions: ask the catalog entry, or read the
error, which names what the effect you asked for actually offers —
`'sideways' is not a measured value of 'animation.gallery.entrance.flyIn''s 'Direction'; it
offers ['fromBottom', 'fromBottomLeft', …]`.

**One setting at a time.** Four effects offer two at once — `emphasis.growShrink` and
`emphasis.spin` (`amount` + `direction`), `entrance.shape` and `exit.shape` (`direction` +
`shapes`) — but each value was measured with the other left at its default, so asking for both
is refused rather than composed.

**`preset.variant` is gone.** A leftover `"variant": null` is ignored; any other value fails
with a pointer to `options`.

### `timing.durationMs` on a gallery preset

A preset's behaviours are measured at one duration, which the catalog records as
`ooxml.measuredDurationMs`. Leave `durationMs` out and that duration is written byte for byte
as PowerPoint wrote it. Give a different one and every animated behaviour's duration and delay
scales in proportion, as PowerPoint itself does; only the discrete visibility toggle does not,
staying at 1 ms and placed at `durationMs - 1` on an exit.

`boldReveal` and `transparency` have no numeric duration at all — PowerPoint shows `Auto` and
writes `indefinite` — so a `durationMs` on either is **refused** rather than ignored.

An option carries its own measured duration, so `durationMs` scales against that rather than
against the tile's. That is what lets the 19 effects with no measured duration of their own be
written at any duration once an option names one.

### Triggers

`start.type` is one of:

| `type` | Meaning |
|---|---|
| `onPageClick` | Starts a new click group — runs on the next click on the slide. |
| `withPrevious` | Joins the current start group — runs together with the previous effect. |
| `afterPrevious` | Opens a new start group inside the current click group — runs when the previous one finishes. |
| `onShapeClick` | Runs when a shape is clicked. Only valid inside `interactiveSequences`. |
| `none` | Refused — see *Not authorable today*. |

- `start.delayMs` is a non-negative delay in milliseconds.
- `start.target` is only accepted for `onShapeClick`, must name an existing element, and must
  equal its own interactive sequence's `trigger.target`. PowerPoint stores one trigger shape
  per sequence, so a second shape needs a second interactive sequence; an `onShapeClick`
  effect in `mainSequence` is an error telling you to move it.
- `interactiveSequences[].trigger` takes the same object as `start`, and its `id` must be
  unique among sequences. That id survives a round trip, but a package PowerPoint wrote
  carries none, so its sequences come back as `interactive-0`, `interactive-1`, by position.
- The **first** effect of an interactive sequence starts on that sequence's own trigger, so
  give it `{"type": "onShapeClick", "target": "<the trigger shape>"}`. `onPageClick` there
  generates the same package but reads back as `onShapeClick`: the trigger is what the XML
  records.

### Timing

```json
"timing": {"durationMs": 500, "repeatCount": 1, "acceleration": 0, "restart": "always"}
```

| Field | Value | Authorable |
|---|---|---|
| `durationMs` | Positive ms. Falls back to the preset's observed duration. | yes |
| `repeatCount` | Non-negative whole repetitions. `1` writes nothing. | yes |
| `repeatDurationMs` | Positive ms. | yes |
| `autoReverse` | Boolean. | yes |
| `acceleration` | `0`–`1` fraction of the duration spent accelerating. | yes |
| `deceleration` | `0`–`1` fraction spent decelerating. | yes |
| `restart` | `always` / `whenNotActive` / `never`. | yes |
| `rewind` | Boolean. Writes `p:cTn/@fill="remove"` in place of the default `hold`. | yes |
| `smoothStart` | Boolean. | **no** — use `acceleration` |
| `smoothEnd` | Boolean. | **no** — use `deceleration` |
| `bounceEnd` | `0`–`1` fraction, like `acceleration`. **Motion paths only.** | yes |

`smoothStart` and `smoothEnd` are the Animation Pane's names for `acceleration` /
`deceleration` at `0.5`, so asking for either is refused with the field to use instead.
`bounceEnd` works only on a **motion path**, and asking for it elsewhere is an error rather
than a silent no-op — PowerPoint's own limit, not sdpm's. Using it also puts the slide's
timing inside an `mc:AlternateContent`, because its attributes are in the PowerPoint 2010
extension namespace; nothing to do about that, import reads it back.

### After animation

What the shape does once its effect has played — the pane's *After animation*. The default is
`none`, which writes nothing at all; `{"afterEffect": {"type": "dim", "color": "#808080"}}` is
the fullest form.

| `type` | What it does | What it writes |
|---|---|---|
| `none` | nothing; the shape stays as the effect left it | no markup — the whole `p:subTnLst` is absent |
| `hide` | hides the shape when **this effect** finishes | `p:set` on `style.visibility`, `masterRel="sameClick"` |
| `hideOnNextClick` | hides it on the next click | `p:set` on `style.visibility`, `masterRel="nextClick"` |
| `dim` | recolours it | `p:animClr` on `ppt_c` |

`color` applies only to `dim`: with it the colour is `a:srgbClr` with your hex, without it
`a:schemeClr val="accent2"` — the scheme colour the pane's `Accent Scheme Color` swatch
writes, **not** `accent1`. On the other three types there is nowhere for a colour to go, so a
colour there is rejected rather than quietly dropped.

### Builds — text and chart

One shape and effect group carries exactly one build, so an effect may ask for text options or a
chart build — never both. Asking for both names them and tells you to split the effect. A chart
build goes on a `chart` element; on any other target it is refused.

```json
{"text": {"sequence": "byParagraph", "unit": "byWord", "interItemDelayPercent": 10}}
```

| Field | Values |
|---|---|
| `text.sequence` | `allAtOnce`, `asOneObject`, `byParagraph` |
| `text.level` | `allParagraphLevels`, `asOneObject`, `byParagraphLevel1`, `byParagraphLevel2`, `byParagraphLevel3`, `byParagraphLevel4`, `byParagraphLevel5` |
| `text.unit` | `byParagraph`, `byWord`, `byCharacter` |
| `text.interItemDelayPercent` | Percentage of the duration between items. **Required** whenever `unit` is `byWord` or `byCharacter` — the capture records no default interval, so sdpm will not guess one. |
| `text.reverseOrder` | Boolean — animate items in reverse. |
| `text.animateBackground` | Boolean — animate the shape together with its text. Defaults to whatever the preset's own capture records. |
| `chart.build` | `chartAllAtOnce`, `chartByCategory`, `chartByCategoryElement`, `chartBySeries`, `chartBySeriesElement` |

**Set `sequence` or `level`, not both.** Both write into the one `p:bldP` this effect has, so
a package carries only one and a round trip returns whichever the bytes resolve to; each
survives on its own, so the pair buys nothing and generation warns when it sees both. They
must also agree — `asOneObject` with `byParagraphLevel2` is rejected with both values named,
while a level that only refines its sequence generates correctly.

Four spellings write bytes another spelling also writes, so a round trip returns the other:
`level`/`sequence: "asOneObject"` and `unit: "byParagraph"` come back as nothing, and
`level: "allParagraphLevels"` comes back as `sequence: "allAtOnce"`. The animation is
identical either way; only the JSON differs.

Use `target.paragraphRange` to animate a slice of the paragraphs rather than build the whole
text frame.

### `behaviors` — the advanced form

Replace `preset` with `behaviors` to write PowerPoint's behavior primitives directly.

```json
{"behaviors": [{"type": "motion", "path": "M 0 0 L 0.25 0", "pathEditMode": "relative", "origin": "layout", "durationMs": 700}]}
```

| `type` | Required payload | Other fields |
|---|---|---|
| `motion` | `path` | `pathEditMode` (`relative`/`fixed`), `origin` (`parent`/`layout`), `rotationAngle` (degrees), `pointTypes` |
| `color` | `to` (six-digit sRGB hex) | — |
| `scale` | `to` as `{"x": 1.5, "y": 1.5}` | — |
| `rotation` | one of `by`, `fromValue`, `to` (degrees) | — |
| `property` | one of `by`, `fromValue`, `to`; plus `attrName` | `calcMode` (`discrete`/`lin`/`fmla`), `valueType` (`str`/`num`/`clr`) |
| `command` | `command` | `commandType` (`evt`/`call`/`verb`, default `call`), `value` |
| `filter` | `filter` or `transition` | `transition` is `in`/`out`/`none` |
| `set` | `to`; plus `attrName` | — |
| `none` | — | persists nothing |

Every behavior may carry its own `durationMs`; otherwise it inherits the effect's. A payloadless
behavior is an error, not an empty node, and so is a list containing only `none`. Out-of-enum
attribute values fail with the allowed values rather than reaching the package, so PowerPoint
never shows a repair prompt.

## Not authorable today

These are in the catalog with their PowerPoint evidence and are **preserved** when they arrive
from an imported PPTX, but sdpm refuses to *write* them from semantic JSON:
`animation.sound.effect`, `animation.sound.stopPreviousSound`,
`animation.media.bookmarkTrigger` (a bookmark as a start trigger), `animation.start.none`,
`animation.timing.smoothStart` and `animation.timing.smoothEnd`. So is every gallery preset
outside the preset table above (`animation.gallery.`), every
`animation.effectOptions.direction.` scripting name, a `media` command other than
`mediaPlay`, a custom motion path, and every SmartArt build (`animation.smartArt.build.`).
The refusal is deliberate and unconditional, because a silent default substitution would lose
the user's setting, and it names the key, the recorded gap and the slide:

```
slide 'intro': mainSequence[0].timing.smoothStart cannot be generated: catalog entry
'animation.timing.smoothStart' is semantic-preservation-only (<recorded gap>).
```

A SmartArt build is the one thing above an import does not preserve: sdpm cannot place a
SmartArt on a slide, so an import leaves out the animation on one and returns a warning naming
it.

`sound` must stay `null`: a sound needs an audio part plus a package relationship the writer
does not create. Its shape is still validated when present — `src` a safe workspace-relative
path, `mediaType` starting with `audio/`, `loop` a boolean — so an authored sound is refused
by name rather than quietly ignored.

An imported animation sdpm could not read semantically is preserved as raw XML in the import
bundle, and the slide carries a `_rawTiming` reference instead of an `animations` field. Do
not hand-edit a sidecar or write `_rawTiming` yourself; to replace raw motion with authorable
motion, delete the reference and write `animations` instead. The import workflow's own guide
holds what comes back semantically, what stays raw, and why.

## When a target is checked

A slide with an `include` or an `override` does not carry its own element list, so saving it
reports nothing about `target.element`: checking against the elements the file happens to
declare would call a perfectly good inherited target unknown. The build resolves both and
checks the resolved slide, so a misspelled target is still refused — at build rather than at
save. If you want the earlier signal on an `override` slide, build it.

## Related guides

- `read_guides(["transitions"])` — slide transitions, their option sets, Morph and `morphId`.
- `read_guides(["animation-craft"])` — whether to animate at all, which effect to pick, how
  long it should run, how to stagger a group. This guide covers what is possible; that one
  covers what is worth doing.
- `slide-json-spec` — everything else about slide JSON.

An imported deck's motion, the raw closure and the full round-trip account belong to the
import workflow, not here.
