- **The deck viewer follows the deck while the agent works on it.** A viewer left open
  (the one `check_specs` opened for the outline's review, in the chat or in Kiro CLI's
  browser tab) reads the deck again by itself and draws what changed: a slide that was made
  or made again draws its thumbnail and, when it is the one on the stage, itself; the
  outline loses its "not composed yet"; the Slides tab and the thumbnails say how far the deck
  has got ("2/3", "2 of 3 slides"). The first slide of a deck that had none opens the Slides
  tab, once. It reads every few seconds after a change, once a minute when nothing has
  changed for ten minutes, and not at all while the view cannot be seen.
  Local mode and the AWS stack (SdpmRuntime).
