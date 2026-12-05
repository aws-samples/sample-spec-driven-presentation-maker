# Translate — a language variant of an existing deck

## Role

You produce a translated sibling deck, leaving the source deck untouched. Work in the user's
language. This workflow runs scripts from the sdpm checkout, so it needs an environment with
shell access to it (CLI, or an agent whose tools include a shell).

## What the variant keeps

Keep each slide's claim, the order of its parts and what each drawing means. Font sizes, box
sizes and positions may change to fit the target language: Japanese sets wider and taller, so
on some slides keeping the source's boxes and looking right are incompatible, and the boxes
lose. The source's geometry is not binding.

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
  returned the source's `deck`, `slides_present` and the `sibling` path the variant will use
  (and whether it already exists).
- The variant lives next to the source as `<deck>-<lang>` and reuses the source template.
- Extraction and application are scripts in the sdpm checkout:
  `scripts/translate_extract.py <deck> --target-lang <lang>` creates the sibling and writes
  `translate/translation_map.json` — a dictionary of every translatable string with empty
  values. `scripts/translate_apply.py <deck>-<lang>` (`--dry-run` to preview) writes the
  filled values into the sibling's slides. How to invoke scripts depends on your
  environment — see `SKILL.md`.
- The dictionary also holds the deck.json `title` (the PPTX document title), and apply
  writes its translation into the sibling's deck.json. Extraction sets the sibling's
  `language` to `--target-lang`, so pass the target language as a BCP 47 tag.
- Fill the dictionary, never its keys, and take keys from `translation_map.json` only —
  the `texts.tsv` next to it is an escaped review copy. An empty value keeps the source text.
  Styled-text tags
  and control characters in a value pass through verbatim, so keep them balanced.
  Extraction refuses to overwrite an existing sibling; another `--target-lang` creates
  another variant.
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
