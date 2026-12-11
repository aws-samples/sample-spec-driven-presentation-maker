---
description: "What an imported PPTX's animations and transitions become — switch derivation, which trees come back as editable JSON, the preserved raw closure a rebuilt deck must point at, and which authored spellings do not survive a round trip"
tags: [orchestrator, translate, management]
---

# Imported animations and transitions

Read this when an import reports motion: `deck.json` came back with `animations.enabled` or
`transitions.enabled`, or a slide carries `transition`, `animations`, `_rawTiming` or
`_rawTransition`. `read_guides(["import-pptx"])` is the import workflow this belongs to, and
the authoring contracts are `read_guides(["animations"])` and `read_guides(["transitions"])`.

## Animations and transitions

The converter recovers motion as well as content. What it does, in order:

1. **Switch derivation.** A new import writes `animations.enabled` and
   `transitions.enabled` into the bundle's `deck.json` from what it actually found — `true`
   when the source carried that kind of content, otherwise left out (an absent switch is
   off, so an ordinary still deck imports exactly as it did before this feature existed).
   Step 4 copies both switches into the active `deck.json`. Hand-edit sync is different: it
   **preserves** a switch the user already set explicitly and derives only a missing one.
2. **Semantic extraction.** A transition or timing tree is turned into plain slide JSON
   (`transition`, `animations`, element `id` / `morphId`) only when every persisted
   behaviour affecting playback is recognized — including the `mc:AlternateContent` form,
   where the first satisfied `mc:Choice` wins and the `Fallback` is used otherwise. All
   three Morph variants, catalogued transition options, duration, advance settings, the
   authorable presets, sequences and their order, triggers and the writable timing values
   come back as editable JSON with stable effect IDs. A targeted shape inside a group gets
   its `id` on the group's child. Inside a group kept as `_groupXml` the children are not
   built, so its `id` is on the group, in `_groupMemberIds` (shape id in that XML → `id`).
3. **Raw fallback.** A partially recognized tree is **not** trimmed down to the part sdpm
   understands. The original XML, its retained Choice/Fallback branches, its namespaces, its
   shape-reference → logical-ID mapping and the package parts it depends on go into
   `animations/` in the immutable bundle, with `animations/manifest.json` declaring that
   whole closure and a SHA-256 per file. The slide keeps a four-field reference whose
   `reason` says why. On regeneration the replay remaps shape and relationship IDs; if a
   part or target cannot be rebuilt, generation fails instead of emitting a dangling `rId`.

   Both paths need the animated shape to exist in the slide JSON, and a shape the converter
   does not carry over (a SmartArt, for one) has no node. Motion addressed to such a shape
   is left out and the import goes on, returning one `warnings` line per thing left out,
   each naming the slide, the shape and why it is absent. **Report every line to the
   user**: nothing in the slide JSON records it. Timing that was read as JSON loses only
   the effects on that shape, and an effect that played with one of them keeps its click.
   Timing that could only be kept raw is left out whole for that slide, because raw XML
   cannot have one shape cut from it. A target missing for any other reason still stops
   the import (`the imported timing targets shapes that produced no slide JSON node`).
4. **Verification.** After the Step 4 build, check the deck actually kept its motion: the
   bundle `deck.json` switches are in the active `deck.json`; every slide that had a
   `transition` / `animations` field still has it; `generate_pptx` returns without a
   capability-gap error. A refusal naming a catalog key (`animation.*` / `transition.*`) is
   the expected, honest outcome for a setting sdpm can preserve but not yet write — report
   it; do not delete the field to make the build pass. Animated playback itself is not
   verifiable here: previews are single frames.

The authoring contract for editing any of this afterwards is `read_guides(["animations"])`
for object animations and `read_guides(["transitions"])` for slide transitions. Do not load
either when the imported deck turned both switches off and no slide carries those fields.

### What does not come back as written

A few authored spellings write bytes another spelling also writes, so import returns the other
one. Nothing is lost from the package — the animation is identical — but the JSON differs, so
a deck that is authored, built and re-imported will not diff clean on these fields:

| Written | Comes back as | Why |
|---|---|---|
| `text.level: "asOneObject"` | nothing | an empty `p:bldP`, which is also a preset's bare build marker |
| `text.sequence: "asOneObject"` | nothing | the same empty `p:bldP` |
| `text.level: "allParagraphLevels"` | `text.sequence: "allAtOnce"` | both write `build="allAtOnce"` |
| `text.unit: "byParagraph"` | nothing | writes no `p:iterate` at all |
| `text.animateBackground: true` on a preset that already animates its background | nothing | identical to writing nothing |
| a behavior `color.to` with a leading `#` | six digits, no `#` | the package stores six digits |
| a behavior `command` carrying its argument inline | `command` + `value`, split at the bracket | the package delimits the argument |

`bldLvl` is what decides between the two paragraph families: `build="p"` alone is
`text.sequence`, and the same token with a level is `text.level`.

On an **entrance preset** the three inert build fields write nothing at all, so losing them on
import costs nothing. On a **motion path** they add a `p:bldLst` entry that import does not
return, so a round trip drops it. A **transition** sound is the one asymmetry in the other
direction: import reads it into `transition.sound` and copies the audio part, but the writer
refuses that field, so regenerating such a deck fails until the gap closes. Set
`transition.sound` to `null` to regenerate without it.

---

## Carrying it through the import workflow

These change three places in `read_guides(["import-pptx"])`:

- **Step 2.** The bundle holds `deck/animations/*` — the preserved raw XML, the package parts
  it depends on, and `animations/manifest.json` listing that closure with a SHA-256 per file —
  and `deck/media/*` when a transition or effect referenced an audio or media part, copied and
  referenced by deck-relative path.
- **Step 4.** Carry the switches the import derived, or the rebuild turns an animated deck into
  a still one, and keep every motion field exactly as the bundle wrote it:

  ```python
  for feature in ("animations", "transitions"):
      if feature in imported:
          deck[feature] = imported[feature]
  ```

  `transition`, `animations`, `morphId`, `id`, `_groupMemberIds`, `_rawTiming` and
  `_rawTransition` are never rewritten or stripped. A slide carrying a raw reference also
  needs its closure activated, as below, or the build fails rather than quietly dropping
  the animation.
- **After the build.** Check the deck kept its motion: the bundle `deck.json` switches are in
  the active `deck.json`, every slide that had a `transition` / `animations` field still has
  it, and `generate_pptx` returns without a capability-gap error. A refusal naming a catalog
  key (`animation.*` / `transition.*`) is the expected, honest outcome for a setting sdpm can
  preserve but not yet write — report it; do not delete the field to make the build pass.
  Animated playback itself is not verifiable here: previews are single frames.

### Limits on imported timing XML

On top of the existing attachment limits: depth at most 256, at most 100,000 elements per
slide, no DTDs and no external entities. A violation is `IMPORT_LIMIT_EXCEEDED`. With
animations disabled for a slide whose raw tree mixes media and object timing, the importer
reconstructs media-only timing and suppresses the object-animation branches; if it cannot
separate the two safely, generation fails before any output is published.

---

## Preserved animations: point the rebuilt deck at the closure

Animations and transitions the converter could decode are already plain JSON in the slide
files and need nothing extra. Anything it could not decode was preserved as raw XML in the
bundle, and the slide holds only a small reference:

```json
{"_rawTiming": {"sidecar": "animations/slide-003-timing.xml", "sha256": "…",
                "manifest": "animations/manifest.json", "reason": "…"}}
```

**Do not copy the closure. Point at it**, exactly as Step 4 points `deck["template"]` at the
bundle. The bundle already holds the sidecars, the manifest and every binary part the
manifest declares, with the bytes the manifest's SHA-256 values were taken from.

The build derives the root for a raw reference from its `manifest` path — the directory that
owns the `animations/` subtree — and resolves every path *inside* the manifest against that
root. So redirecting `manifest` into the bundle moves the whole closure there in one field:

```python
for slug in slugs:
    slide = read_json(f"slides/{slug}.json")
    changed = False
    for key in ("_rawTiming", "_rawTransition"):
        reference = slide.get(key)
        if isinstance(reference, dict):
            reference["manifest"] = f"{bundle_path}/deck/animations/manifest.json"
            changed = True
    if changed:
        write_json(f"slides/{slug}.json", slide)
```

Change `manifest` and nothing else. `sidecar`, `mediaOnlyPath`, `sha256` and `reason` stay
byte-identical to what the bundle wrote, because they are relative to that same root and are
looked up in the manifest by those exact strings.

This needs no binary copy, which matters because `run_python` writes text only: an audio or
video part a preserved fragment depends on could never reach the active deck that way. It
also behaves identically on Local and Cloud, since `bundlePath` is deck-relative on both.

Do not delete a `_rawTiming` / `_rawTransition` reference, hand-edit a sidecar, or edit the
manifest to make a build succeed: all three throw away a setting the source file carried. If
the build still reports a missing or mismatched part, the bundle is incomplete — report that
rather than trimming the reference.

---
