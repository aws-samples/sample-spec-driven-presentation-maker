- **The deck viewer in MCP Apps clients is the Web UI's deck surface.** `show_deck` and
  `check_specs` open the Brief, Art direction, Outline and Slides tabs of the Web UI's deck
  page, with its words. A comment is a frame on the slide with a card beside it, and the
  comments are sent from a tray with **Request changes**; after sending, the tray says they
  were passed to the chat and offers to put them back as drafts. The outline is chapters and
  claims with the chosen slide's detail beside it, edited in place; **Send changes** saves
  `specs/outline.md` and then passes the diff to the chat, so the agent no longer applies it
  itself. The Art direction tab can choose a style or a template and pass the choice to the
  chat. A deleted comment, slide or chapter can be brought back with Undo. A slide the agent
  is building is drawn as it changes, and the stage moves to a slide the agent made again,
  not within 3 seconds of choosing one yourself. The thumbnails are always shown, beside the
  slide from 1024 px wide and under it below that; the strip no longer folds. A row of the
  outline no longer opens its slide. Below 481 px the header's controls go to a second row.
  In full screen the art direction's sample slides are one column. A view opened before the
  update cannot send an outline edit; open it again. Local mode and the AWS stack
  (SdpmRuntime).
