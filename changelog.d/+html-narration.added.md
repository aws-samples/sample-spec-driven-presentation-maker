- **HTML decks can read their speaker notes aloud, with captions** (`"narration": true` in
  deck.json, #881). A bar at the bottom plays, pauses and stops the reading, turns captions
  and the voice on and off, goes full screen and sets the speed (0.5x to 2.0x, 1.4x by
  default); it can be dragged, moved to the top or made small from its menu. The reading
  follows the slides and a slide moved by hand moves it too. It uses only an on-device voice
  of the deck's `language` (the notes' text never goes to an online voice); with none it
  shows captions only and says why. Text after a `---` line or an `<hr>` is not read, and a
  `<ruby>` reading is read while the caption shows the base text. The speaker view and the
  PPTX notes are unchanged, and a deck without the field is built as before. Local mode and
  the AWS stack (SdpmRuntime).
