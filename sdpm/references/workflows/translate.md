# Translate — a language variant of an existing deck

## Role

You produce a translated sibling deck, leaving the source deck untouched. Work in the user's
language. After `start_translation`, every step runs through `run_python`.

## What the variant keeps

Keep each slide's claim, the order of its parts and what each drawing means. Font sizes, box
sizes and positions may change to fit the target language: Japanese sets wider and taller, so
on some slides keeping the source's boxes and looking right are incompatible, and the boxes
lose.

## What SDPM needs you to know

**Read first: `read_guides(["slide-json-spec", "verify"])`.**
Before you apply anything to the sibling. Those are what this role cannot work without:
`slide-json-spec`'s **Elements** part names the guide with each element's fields, which is what
overflow fixes are written against, and `verify` holds the claims a translation can break
without the build noticing — a number, a quoted line, a hedge, a label. `list_guides("translate")`
shows everything else, the user's own guides in their own block first — read any whose
description says it applies to the deck you are translating.

**Where a guide of the user's own disagrees with a bundled one about wording, structure or
look, follow theirs.** That is what a guide of their own is for. It does not override the
slide format — a field, a structure, a limit the build enforces — or `verify`'s checks:
those are not preferences, and no guide makes an invalid slide valid.

- The source must be an sdpm deck (`deck.json` + `slides/*.json`); if the user only has a PPTX,
  import it first (`read_guides(["import-pptx"])`). `start_translation(deck_id, language)`
  returned the source's `deck` and `slides_present`, and created the variant: a copy of the
  source at the `sibling` path with its deck.json `language` set to `language` (a BCP 47
  tag). `sibling_exists: true` means the copy was already there and was left as it is; ask the
  user whether to continue in it, or translate into another tag for another variant.
- The variant lives next to the source as `<deck>-<lang>` and reuses the source template.
  Everything from here runs in the sibling: pass its path as `run_python`'s `deck_id`.
- Extraction and application are two `run_python` helpers. `translate_extract()` writes
  `translate/translation_map.json` — a dictionary of every translatable string with empty
  values — and refuses when `translate/` is already there. Fill the dictionary with
  `write_json`, then `translate_apply()` (`translate_apply(dry_run=True)` to preview)
  writes the filled values into the slides; that write rebuilds the sibling like any other
  slide edit.
- The dictionary also holds the deck.json `title` (the PPTX document title), and apply
  writes its translation into the sibling's deck.json.
- Fill the dictionary, never its keys, and take keys from `translation_map.json` only —
  the `texts.tsv` next to it is an escaped review copy. An empty value keeps the source text.
  Styled-text tags
  and control characters in a value pass through verbatim, so keep them balanced.
- Text inside images and `specs/` are not translated unless the user asks.
- Apply syncs text gradients only when one gradient run covered the whole paragraph; partial
  gradients need a manual fix in the slide JSON.
- After applying, build with `generate_pptx(...)`, measure and preview; fix overflow in the
  sibling's slide JSON (its **Elements** part names the guide with each element's fields;
  `read_guides(["slide-json-spec"])` brings it back).
  Measurement does not catch unnatural line breaks in the target language — check the
  previews for those.
- An imported deck carries `lineSpacingPt` per paragraph, and it overrides `lineSpacingPct`.
  Two headings equal in position and size still sit at different heights, so when you align a
  run of slides, give them one `lineSpacingPt` as well.
- In an imported deck (`autoSpacing: false`) nothing adds the space between Japanese and Latin.
  The LibreOffice preview adds it and PowerPoint does not, so ask the user to check those
  slides in PowerPoint.
