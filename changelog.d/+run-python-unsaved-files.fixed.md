- **`run_python` says which files it wrote that a deck does not keep.** The cloud server
  stores only the places a deck keeps (`deck.json`, `deck.css`, `slides/`, `specs/`,
  `includes/`, `attachments/`, `reviews/`), so a file written anywhere else, such as
  `data/stores.csv`, was dropped without a word and the next composer found no data. On the
  AWS stack the result now lists such files under `notSaved` (they are still not saved); on a
  local install it lists them as kept here but not saved on the cloud server, and the files
  stay. Files that were there before the call and files the server writes itself (build
  outputs, previews) are not listed. The list of kept places is now defined once in
  `sdpm.engine.schema` (`KEPT_DECK_PATHS`), and the orchestrator's brief rule says that
  source data it puts together goes under `attachments/` (outside the read-only
  `attachments/imports/`). Local mode and the AWS stack (SdpmRuntime, SdpmData).
