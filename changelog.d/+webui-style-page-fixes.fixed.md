- **Comments on a style's slides are sent with the right coordinates, and the comment card
  keeps the keyboard.** On the Styles page the comment layer was about 1,920 px wide over a
  slide of about 830 px, so a frame was sent with its x and width shrunk to less than half
  (a frame over the middle of the slide went out as `[212, 271, 423, 542]` instead of about
  `[480, 270, 960, 540]`). Drawing the first frame opened the chat and moved the focus to the
  chat input; the focus now stays in the frame's card. Esc on a button of an open comment card
  on a deck closed the chat as well; it now closes the card only. Opening `/styles/#<name>`
  directly no longer gives a hydration error. Local mode and the AWS stack (Web UI).
