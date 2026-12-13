- **A translation is one deck, made through `import_attachment`** (#829). Translating a PPTX
  used to leave two decks: the imported one and its `<deck>-<language>` copy. Now the PPTX is
  imported and translated in place, and the original is the PPTX in the import bundle. To keep
  an sdpm deck's original, the orchestrator creates a new deck with `init_deck_workspace` and
  calls `import_attachment(source=<the source deck>, deck_id=<the new deck>)`:
  `import_attachment` now takes an sdpm deck as its source (its directory on a local install,
  its deck id on the AWS stack, after a read check on it) and copies `deck.json`, `deck.css`,
  `slides/`, `specs/`, `includes/` and `attachments/` into the new deck, which has to be empty
  and neither inside the source nor holding it; symlinks stay symlinks. No tool creates a deck
  as a side effect any more. `run_python`'s `translate_extract()` / `translate_apply()` work
  on the deck `run_python` runs in, on the AWS stack too (the Code Interpreter session gets the two scripts), and `translate/` is now one
  of the places a deck keeps (`KEPT_DECK_PATHS`), so the dictionary survives between calls
  there. Local mode and the AWS stack (SdpmRuntime).
