- **A comment's card no longer covers its frame in a narrow window, and an interrupted drag
  leaves nothing behind.** The card went to the right of its frame, or to the left when the
  right had no room, even where neither side had room, and then sat on top of the frame. It
  now goes below the frame, or above it, before it covers anything. A drag that the browser
  takes away mid-way (the pointer capture is lost) is cancelled, so no half-drawn frame stays
  on the slide and a frame being moved goes back to where it was. An Esc that the comment
  tool used (closing a card, clearing a selection, leaving the tool) is no longer passed on
  to the browser. Local mode and the AWS stack (Web UI via `scripts/deploy_webui.sh`).
