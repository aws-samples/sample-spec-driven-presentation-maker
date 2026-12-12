- **Small faults in the deck viewer and the style gallery.** Where a scrollbar takes room
  (Windows, Linux, a Mac with a mouse) a view could keep a scrollbar with nothing to
  scroll, and was then 15 px narrower and its slide 8 px shorter, so one tab had two
  heights depending on the tab it was reached from; a view's own page no longer scrolls
  while its frame fits it, and still does in a frame the host does not make tall enough.
  In full screen on a screen wider than a slide, the Slides tab was 99 px taller than the
  screen and its thumbnail strip was under the bottom of it; the slide is now sized by the
  room between its own rows. Every slide with a dark background had a light hairline down
  its right edge and along its bottom in a dark view. The hint under the slide was three
  lines where it was written as one row. The deck's own name in the header lost its last
  letters while part of its folder path was still shown. A filled button in the dark theme
  was white on a light blue at 2.85:1 and is now 4.63:1 (WCAG AA asks 4.5:1). A long slug
  ran a narrow panel off its side. Under 480 px the Slides tab was a button with no
  accessible name, and the tabs now name their panels. A deck of one slide was counted as
  "1 slide" in Japanese; the Outline tab, the gallery's "pinned" and "yours" marks and its
  previews' titles are in Japanese when the view is; and each card's buttons say which
  style they are for, where every card's read "Use this style". A view could also report
  its inline size to a host that had just taken it to full screen. Local mode and the AWS
  stack (SdpmRuntime).
