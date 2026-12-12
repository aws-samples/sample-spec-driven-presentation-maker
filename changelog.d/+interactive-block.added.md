- **A PPTX slide can hold a part the presenter operates: the `interactive` element**
  (experimental). `{"type": "interactive", "src": "includes/latency.html", "x": …}` puts a
  block of HTML on the slide, in a box beside the slide's own text; in PowerPoint it
  runs in a web view during the slide show and in the editor, and a reader that has none
  (iPhone, Android, a PDF, a print, sdpm's own preview) shows a picture of its first state.
  The file is written the way PowerPoint's own *Create interactive slide* feature writes one,
  read from decks it made: Microsoft has not published that form, so it may stop working. A
  deck built this way opened and ran in PowerPoint for the web; PowerPoint for Windows, Mac
  and iPad were not tried. The block's source is one root element with its style and script,
  laid out in px like the slide, and the build makes it one self-contained document: deck
  images, stylesheets and scripts go in, ECharts and D3 come with `data-libs`, the slide's
  theme colours, the deck's fonts and the style's tokens are there as CSS variables, and
  its own policy allows nothing from outside. That policy is a check the build makes while
  it takes the picture, where a block that reaches for the network is reported; it is not
  what holds a block in PowerPoint, which was measured (PowerPoint for the web) to apply a
  policy of its own instead and to refuse a fetch, an image and a script from other hosts.
  The block's file has to be inside the deck folder, in a local build too. A file that is
  a complete HTML document is used as written, with a warning that the build did not check
  it. Taking the picture is the one time the build runs a block, so what it did then is
  reported: script errors, dialogs, frames, and a script that never returns, which is given
  up on after 15 s and not tried again by the running sdpm until the file changes (kept in
  memory only, so a machine that was slow once is not held to it). A shape with content that
  shares a block's place is named, since one of the two hides the other, and the layout
  check counts a block as part of its slide. The title and the line under it stay slide
  text: the block holds what is operated and what changes with it, and a block that lies
  where the layout puts the title, with no text of the slide there, is named (a block with
  no box fills the slide, for a slide that is all block on a layout without a title). The
  wrapper deals once with what PowerPoint's
  web view was measured to
  do that a browser tab does not: it lays a block out smaller than it is and scales it up
  (the stage keeps its px size, `block.ratio` keeps a canvas sharp), it loads no font from a
  `data:` URL (an `@font-face` of a deck file is handed over as bytes instead), and it runs a
  block before its slide is on screen (`block.onShow`). The picture is taken in the browser
  the HTML deck check uses and kept until the block changes; `poster` gives one instead.
  What goes wrong (a missing file, a script error, no browser for the picture) comes back
  with the build's warnings, naming the slide and the file. An import brings a block back as
  a block, its document byte for byte, where it used to become a still picture without a
  word, so a block survives import, translation and rebuild; that covers blocks PowerPoint
  made. What is inside a block is not measured, spell-checked or translated by sdpm. The
  contract is in the new `slide-json-interactive` guide. Local mode; the AWS stack builds it
  from the same code (redeploy SdpmRuntime) and was not tried.
