- **Removed and renamed slides drop out of slide search.** Rebuilding a deck now deletes
  every search entry the deck had, found by its deck id, before it writes the current
  slides, so a slide taken out of the outline or given a new id is no longer returned by
  `search_slides` or the Web UI's slide search. Other decks' entries are not touched. The
  AWS stack (SdpmRuntime): the runtime role is allowed `s3vectors:QueryVectors` and
  `s3vectors:GetVectors` on the KB index.
