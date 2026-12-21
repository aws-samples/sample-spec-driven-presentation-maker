- **HTML decks can read their speaker notes aloud, with captions** (`"narration": true` in
  deck.json, #881). A bar at the bottom plays, pauses and stops the reading, turns captions
  and the voice on and off, goes full screen and sets the speed (0.5x to 2.0x, 1.4x by
  default); it can be dragged, moved to the top or made small from its menu, and it fades
  while the reading goes on until the pointer moves. The reading follows the slides, a slide
  moved by hand moves it too, and on a phone it scrolls reveal.js's scroll view. It uses only
  an on-device voice of the deck's `language`, with its region and script (the notes' text
  never goes to an online voice), passes over novelty voices such as Albert unless the reader
  picks one, and keeps the voice while it reads. With no voice, or one that twice does not
  start, it goes on with captions only and says why. Text after a `---` line or an `<hr>` is
  not read, and a `<ruby>` reading is read while the caption shows the base text. In the Web
  UI, `S` pressed inside a narrated deck opens the speaker view, and Present shows one full
  screen button. The speaker view and the PPTX notes are unchanged, and a deck without the
  field is built as before. Local mode and the AWS stack (SdpmRuntime).
