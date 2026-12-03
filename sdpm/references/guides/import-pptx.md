---
description: "Convert an attached PPTX into an editable deck (invoked when read_attachment returns guideInstruction for import-pptx and user intent is edit)"
tags: [orchestrator, translate, management]
---

# Import PPTX (Edit Existing Presentation)

Invoke this guide when **both** are true:

1. `read_attachment` response contains `guideInstruction` pointing to
   this guide (kind=pptx), AND
2. The user's intent is confirmed to be **editing** the PPTX (not using
   it as reference material for a new deck).

If intent is ambiguous, use the `hearing` tool **once** to confirm before
entering this guide. If the user wants to use the PPTX as reference, stop
here and follow the normal briefing flow (use `read_attachment` to
access content when writing `specs/brief.md`).

## Overview

This guide is the complete workflow for the edit branch. The user already
provided the PPTX itself — that *is* the brief. The PPTX-derived
**placeholder template** is retained inside the immutable import bundle. Step 4
points the active deck at that read-only template, so there is no template
selection step: the deck builds against the source PPTX's own layouts.

Steps 1 → 6 generate brief / outline / build / art-direction from the
PPTX content automatically; the only user-facing question is the final
review at Step 6.

The build (Step 4) runs **before** art-direction (Step 5) on purpose.
art-direction.html is consumed by the **composer** when the user
later asks to edit slides — the initial reproduction does not need
it. Building first against the source's own placeholder template
lets you read the rendered slide previews and use them as ground
truth when authoring art-direction.html.

User-facing `hearing` calls in this guide:

- **Step 6** — final review and hand-off to the edit loop.

Between Step 1 and Step 6, do not call `hearing`. Generate everything
from the PPTX content already in your context.

## State you must carry through the guide

The `read_attachment` response header and the attachment marker
`[Attached:{"v":1,"name":"...","source":"..."}]` provide:

- `source` — Step 2 (`import_attachment(source=<source>, ...)`)
- `fileName` — Step 1 (`init_deck_workspace(name=<derived from fileName>)`)
- `slideCount`, `themeHints` — Step 4 validation and style selection

These values stay in your conversation context. If you cannot locate
them, scroll back through the prior tool responses — do not ask the
user to re-upload.

---

## Step 1 — Initialize the deck

Call `init_deck_workspace(name=<suggestedName>)` — **do NOT pass a template
argument**.

- Neither Cloud nor Local `init_deck_workspace` accepts a template parameter.
  The bundle template path, fonts, and `defaultTextColor` are assigned to
  `deck.json` in Step 4; the immutable bundle itself is not modified.
- Returns the new `deck_id` (directory path in Local, deckId in Cloud).

---

## Step 2 — Import converted files

Call `import_attachment(source=<source>, deck_id=<deck_id>)`.

The tool converts the PPTX and commits an immutable bundle into the deck:

- `attachments/imports/{importKey}/deck/template.pptx` — PPTX-derived placeholder template
- `attachments/imports/{importKey}/deck/deck.json` — fonts / defaultTextColor
- `attachments/imports/{importKey}/deck/slides/slide-NN.json` — per-slide JSON
- `attachments/imports/{importKey}/extracted/images/*` — extracted images
- `attachments/imports/{importKey}/deck/animations/*` — only when the source carried
  animations or transitions sdpm could not decode semantically: the preserved raw XML, the
  package parts it depends on, and `animations/manifest.json` listing that closure with
  hashes
- `attachments/imports/{importKey}/deck/media/*` — only when a transition or effect
  referenced an audio/media part: the copied asset, referenced by deck-relative path

The returned JSON includes `importKey`, `bundlePath`, `deckJson`, and
`files[]`. Keep `importKey` — Step 3 and Step 4 need it to locate the
imported per-slide files within the bundle.

---

## Step 3 — Prepare brief and outline

Populate `specs/brief.md` and `specs/outline.md` from the committed bundle before
building. The `bundlePath` returned by Step 2 is deck-relative and identical on
Local and Cloud (for example `attachments/imports/<importKey>`). Bundle files are
read-only: use `read_json` / `read_text` to inspect them, and write only to active
workspace paths such as `specs/` and `slides/`.

First inspect the imported slides:

```python
bundle_path = "<result['bundlePath'] from Step 2>"
slides_path = f"{bundle_path}/deck/slides"
for name in sorted(list_files(slides_path)):
    data = read_json(f"{slides_path}/{name}")
    title = data.get("title") or ""
    if isinstance(title, dict):
        title = title.get("text", "")
    print(name, "::", title)
```

Call via `run_python(purpose="Inspect PPTX slides", code=<above>, deck_id=deck_id)`.
Then write `specs/brief.md` with concise source summaries and bundle-relative evidence
paths. Summarise each imported slide yourself and write `specs/outline.md` with one
non-empty line per slide:

```python
pairs = [
    ("slide-01", "Introduction to the system"),
    ("slide-02", "Storage classes overview"),
]
write_text("specs/outline.md", "\n".join(f"- [{slug}] {message}" for slug, message in pairs) + "\n")
```

Do not call `hearing` in Step 3. If source content is sparse, keep the generated specs
succinct rather than asking the user.

---

## Step 4 — Activate slides + build + preview (single `run_python`)

The import tool itself never writes deck-root template, slides, or images. In one
`run_python` call, select data from the immutable bundle into the active deck:

```python
bundle_path = "<result['bundlePath'] from Step 2>"
slides_path = f"{bundle_path}/deck/slides"
slugs = [name.removesuffix(".json") for name in sorted(list_files(slides_path))]
image_mapping = {<paste result['imageMapping'] from Step 2>}

# Point the active deck at the immutable bundle template; do not copy or modify it.
deck = read_json("deck.json")
imported = read_json(f"{bundle_path}/deck/deck.json")
deck["template"] = f"{bundle_path}/deck/template.pptx"
deck["fonts"] = imported.get("fonts", {})
deck["defaultTextColor"] = imported.get("defaultTextColor")
# Carry the motion switches the import derived from the source. Dropping them would
# rebuild an animated deck as a still one.
for feature in ("animations", "transitions"):
    if feature in imported:
        deck[feature] = imported[feature]
write_json("deck.json", deck)

def rewrite_image_refs(node):
    if isinstance(node, dict):
        if node.get("type") == "image" and isinstance(node.get("src"), str):
            original = node["src"].split("/", 1)[-1]
            mapped = image_mapping.get(original)
            if mapped:
                node["src"] = f"{bundle_path}/{mapped}"
        effects = node.pop("_originalEffects", None)
        if effects:
            for key, value in effects.items():
                node.setdefault(key, value)
        for value in node.values():
            rewrite_image_refs(value)
    elif isinstance(node, list):
        for value in node:
            rewrite_image_refs(value)

for slug in slugs:
    slide = read_json(f"{slides_path}/{slug}.json")
    rewrite_image_refs(slide)
    write_json(f"slides/{slug}.json", slide)
print("activated:", slugs)
```

Keep every `transition`, `animations`, `morphId`, `id`, `_rawTiming` and `_rawTransition`
field exactly as the bundle wrote it — do not rewrite or strip them. If any slide carries
`_rawTiming` / `_rawTransition`, also activate the preserved closure (next sub-section);
without it the build fails rather than quietly dropping the animation.

Call:

```text
run_python(
    purpose="Activate imported PPTX slides and build",
    code=<above>,
    deck_id=deck_id,
    measure_slides=slugs,
)
```

Keep Step 4 in one call so Cloud writeback, build, preview, and measurement share the
same execution. The active slide JSON may reference bundle images, but code must never
write below `attachments/imports/`. Call `generate_pptx(deck_id=deck_id)` only at final
handoff.

### 4-1. Preserved animations (only when a slide has `_rawTiming` / `_rawTransition`)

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

## Step 5 — art-direction.html (deck-specific style)

Goal: a `specs/art-direction.html` that **describes the source PPTX's visual identity as a
style specification**. Not a re-render of the source deck. The composer reads this file the
next time the user asks to edit slides, and it consumes the tokens.

This step owns none of how a style is written. Two guides do, and both apply unchanged:

1. **`start_style()`** returns the `style` workflow — what a style is, the parts it must have
   in order, the `:root` contract, the text and component class conventions, the
   absolute-positioning rules, and how it is saved. Read it before writing anything, and
   follow it as written — what a style's slides are and what may go on them is settled there,
   and this guide adds nothing to it.
2. **`read_guides(["style-from-pptx"])`** is the part this branch needs on top: the source is
   somebody else's deck, so every token value is read off it with three lenses rather than
   chosen. It names which lens a given token may come from. Inside an import, Lens B's
   `analyze_template` takes the immutable bundle's template from Step 2, and Lens A and Lens C
   read the previews Step 4's build already produced under `previews/`.

Then pull a bundled style in as a structural scaffold — `list_styles()`, pick whichever you
can read most easily (the choice does not reach the output), `apply_style(deck_id, <scaffold>)`
as an MCP tool rather than through `run_python`, and read the copied file once with
`read_text("specs/art-direction.html")`. Its colours, fonts and decorations are examples of
*shape*, never values to keep.

One difference from the `style` workflow: the file is the deck's own, so it is written with
`run_python` into `specs/art-direction.html` rather than saved to the style store through
`run_style_python`. Everything else about building it up, including the order of the saves,
follows the loaded role.

Before this step is done:

- `:root` declares every colour, font and size the slides reference, and no hex or pt value
  appears outside it. `grep` for `style="font-size` and `style="color` to confirm.
- Every token traces to a lens, per `style-from-pptx`'s table. A dark source deck therefore
  ends up with a dark `--color-bg`, not the scaffold's.
- The slides are the `style` workflow's parts, at the style's own density, carrying their own
  content.
- **No rebuild.** Step 4 already produced the as-is reproduction for the user to review. This
  file is consumed the next time the user asks to edit slides; until then the deck stays as
  Step 4 left it.

---

## Step 6 — Present to the user

Surface the visuals. Only the cloud has a preview tool:

- Cloud: `get_preview(deck_id, slugs=[...], quality="high")`
- Local: there is none. Step 4's build already wrote the PNGs; `run_python`'s result lists
  their absolute paths under `preview_files`. Open those.

Then use a single `hearing` (the only user-facing hearing of this
guide) to wrap up: surface what was auto-generated and let the user
direct the next edits. Put the summary into the questions:

- A `single_select` question 「このまま編集に進めますか?」. The
  recommended option goes on to editing as is; its description carries
  what was generated: the brief's gist in 1–2 lines, the outline's page
  count, and the art-direction taken from the original PPTX's theme XML
  and preview images. The other options name what to change (構成 /
  スタイル), each with a one-line description.
- A `free_text` question ("どこを変えたいですか?").

After the user responds, return control to the normal edit loop
(Cloud: `compose_slides`; Local: dispatch composers per your persona's
Delegation to Composer section).

---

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
   come back as editable JSON with stable effect IDs.
3. **Raw fallback.** A partially recognized tree is **not** trimmed down to the part sdpm
   understands. The original XML, its retained Choice/Fallback branches, its namespaces, its
   shape-reference → logical-ID mapping and the package parts it depends on go into
   `animations/` in the immutable bundle, with `animations/manifest.json` declaring that
   whole closure and a SHA-256 per file. The slide keeps a four-field reference whose
   `reason` says why. On regeneration the replay remaps shape and relationship IDs; if a
   part or target cannot be rebuilt, generation fails instead of emitting a dangling `rId`.
4. **Verification.** After the Step 4 build, check the deck actually kept its motion: the
   bundle `deck.json` switches are in the active `deck.json`; every slide that had a
   `transition` / `animations` field still has it; `generate_pptx` returns without a
   capability-gap error. A refusal naming a catalog key (`animation.*` / `transition.*`) is
   the expected, honest outcome for a setting sdpm can preserve but not yet write — report
   it; do not delete the field to make the build pass. Animated playback itself is not
   verifiable here: previews are single frames.

The authoring contract for editing any of this afterwards is
`read_guides(["animations"])`. Do not load it when the imported deck turned both switches
off and no slide carries those fields.

## Notes on lossy conversion

The PPTX→JSON converter has known limitations:

- Connectors are rendered as straight lines.
- Arrow-head styles are not preserved.
- Complex gradients may render differently.
- Some strings are emitted TWICE: once in the slide's `placeholders` dict and
  once as a `textbox` element carrying `_phIdx`. Both point at the same
  placeholder — edit one representation, not both, or the text doubles.

After the first rebuild, render the ORIGINAL pptx (LibreOffice → PNG) and
compare slide by slide — visual regressions are the ground truth; `measure`
warnings alone cannot confirm or rule them out.

Do NOT proactively warn the user about this — the converter is tracked
for improvement separately. Address specific visual regressions only
if the user reports them after previewing the deck.
