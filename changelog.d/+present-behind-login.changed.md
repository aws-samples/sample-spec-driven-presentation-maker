- **Breaking: Present opens a signed-in Web UI page instead of a link to the deck.** On the
  AWS stack, **Present** on an HTML deck now opens `/decks/present/#<deckId>`, behind the same
  sign-in as the rest of the Web UI. The deck fills the window and takes the keys at once, and
  the bar under it has the Web UI's speaker view and full screen. Present is for the signed-in
  reader: there is no Present link to share any more, and a link copied from an earlier
  Present tab stops working. To show a deck to others, share your screen; to give it to them,
  download the PDF or the HTML. `GET /decks/{id}/html?purpose=present` now returns 400; the
  PDF button uses `purpose=print` (15 minutes). AWS stack (redeploy SdpmWebUi).
