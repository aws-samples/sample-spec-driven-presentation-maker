---
description: "Read when the user asks to translate a deck or a PPTX into another language — which deck the translation is made in, what it keeps, and the run_python steps that extract and apply the text"
tags: [orchestrator, translate]
---

# Translate a deck

A translation is an edit of an existing deck: its text changes language, and nothing else
about it is decided again. Work in the user's language. Confirm the target language before
creating anything; it is a BCP 47 tag (`ja`, `en`, `pt-BR`).

**Read first: `read_guides(["slide-json-spec", "verify"])`.** Before you apply anything.
`slide-json-spec`'s **Elements** part names the guide with each element's fields, which is
what overflow fixes are written against, and `verify` holds the claims a translation can
break without the build noticing — a number, a quoted line, a hedge, a label.
`list_guides("translate")` shows everything else for this edit, the user's own guides in
their own block first — read any whose description says it applies to the deck you are
translating.

## Which deck the translation is made in

Every case is the same flow — `init_deck_workspace` → `import_attachment(source=…)` → the
edit — and ends with one deck in the target language:

- **The user has a PPTX.** Import it (`read_guides(["import-pptx"])`) and translate the
  imported deck in place. The original is the PPTX itself, kept in the import bundle; do not
  make a second deck.
- **An sdpm deck, and the user wants the original kept** (the usual case for a translation,
  and what to assume when they do not say). `init_deck_workspace(name)` makes the new deck —
  name it after the source with the language, such as `<name>-ja` — then
  `import_attachment(source=<the source deck>, deck_id=<the new deck>)` copies the source
  into it: `deck.json`, `slides/`, `specs/`, `includes/` and `attachments/`, the template
  reference included. The source deck is the source's directory on a local install and its
  deck id on the AWS stack. Everything from here runs in the new deck.
- **An sdpm deck, translated in place** (the user says so). Edit it as it is. A deck already
  translated in place keeps its `translate/` dictionary, so `translate_extract()` refuses it
  a second time: translate a copy made as above instead, which starts without `translate/`.

Then set the deck's `language` in `deck.json` to the target tag with `run_python`: the PPTX
carries it as its document language.

## What the translation keeps

Keep each slide's claim, the order of its parts and what each drawing means. Font sizes, box
sizes and positions may change to fit the target language: Japanese sets wider and taller,
so on some slides keeping the source's boxes and looking right are incompatible, and the
boxes lose.

**Where a guide of the user's own disagrees with a bundled one about wording, structure or
look, follow theirs.** It does not override the slide format — a field, a structure, a limit
the build enforces — or `verify`'s checks: those are not preferences, and no guide makes an
invalid slide valid.

## Extract, fill, apply

Two `run_python` helpers do the text, in the deck `run_python` runs in (`deck_id`). PPTX
decks only: an HTML deck (`outputFormat: html`) has no slide JSON for them to read.

- `translate_extract()` writes `translate/translation_map.json` — a dictionary of every
  translatable string with empty values — and refuses when `translate/` is already there
  (a dictionary being filled is never overwritten; continue in it). The dictionary also
  holds the deck.json `title` (the PPTX document title).
- Fill the dictionary with `write_json`, never its keys, and take keys from
  `translation_map.json` only — the `texts.tsv` next to it is an escaped review copy. An
  empty value keeps the source text. Styled-text tags and control characters in a value pass
  through verbatim, so keep them balanced.
- `translate_apply()` (`translate_apply(dry_run=True)` to preview) writes the filled values
  into the slides and the deck.json `title`; that write rebuilds the deck like any other
  slide edit.
- An `htmlBlock`'s text lives in its HTML file (`src`, in `includes/`), outside the
  dictionary: translate each block's file with `run_python` as well.
- Text inside images and `specs/` are not translated unless the user asks.
- Apply syncs text gradients only when one gradient run covered the whole paragraph; partial
  gradients need a manual fix in the slide JSON.

## After applying

Build with `generate_pptx(...)`, measure and preview; fix overflow in the slide JSON
(`slide-json-spec`'s **Elements** part names the guide with each element's fields).
Measurement does not catch unnatural line breaks in the target language — check the previews
for those.

- An imported deck carries `lineSpacingPt` per paragraph, and it overrides `lineSpacingPct`.
  Two headings equal in position and size still sit at different heights, so when you align a
  run of slides, give them one `lineSpacingPt` as well.
- In an imported deck (`autoSpacing: false`) nothing adds the space between Japanese and
  Latin. The LibreOffice preview adds it and PowerPoint does not, so ask the user to check
  those slides in PowerPoint.
