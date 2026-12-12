- **The deck viewer is one height on every tab, and both views are that height from the
  moment they open.** For one deck in a 770 px panel the deck viewer was 561 px on Brief,
  556 on Outline and 669 on Slides, 141 px before the deck arrived, and a tab as short as
  its document (229 px for a brief of three lines), so the conversation under a view moved
  whenever a tab was pressed. The three tabs are now exactly as tall as the Slides tab,
  with a document scrolling in what is under its bar; pressing a tab reports no size to the
  host. A reader who shows a whole document, or edits the outline, gets the room on that
  tab and gives it back by leaving it. The style gallery opened as a header alone and grew
  twice; its list is now a slide's height whatever number of styles it holds, from the
  first frame, and opening a style's slides no longer adds the bar that names the style to
  the view's height (45 px, taken back on **Back**): the bar comes out of the room under
  it, and a slide is as large as lets all of it show there. While a deck or the styles are on their way, the view says so where they
  will be, with a ring; when they could not be loaded it gives the reason there, in the
  colour of an error, with **Try again**; a deck with no slides and a gallery with no
  styles say that, where the deck viewer offered to "Select a slide" and the gallery showed
  a header over nothing. A reload that fails leaves the deck on screen. Stepping to a slide
  keeps the one before it, dimmed, until the new one lands, instead of emptying the stage
  first. The line a view answers a button on takes no room while it is empty (a view ended
  in 39 px of nothing where its other sides have 12) and is drawn as an error for what went
  wrong. Buttons and menus are 12 px where they were 12.5, the outline's section titles
  16 px where they were 15, and one weight is "bold" where three were. In the gallery a
  card's picture opens the style's slides, as **All slides** does. A view is served by the
  MCP server, so an existing install shows this once that server is updated and the view
  is drawn again. Local mode and the AWS stack (SdpmRuntime).
