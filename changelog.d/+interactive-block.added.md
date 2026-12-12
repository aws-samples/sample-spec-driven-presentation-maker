- **A PPTX slide can hold a part that moves or is operated: the `interactive` element**
  (experimental). `{"type": "interactive", "src": "includes/latency.html", "x": …}` puts a
  block of HTML on the slide, in a box beside the slide's own text. In PowerPoint it runs
  in a web view, in the slide show and in the editor, and can be moved and resized there;
  where it cannot run (iPhone, Android, a PDF, a print, sdpm's own preview) a picture of
  its first state shows. The file is written the way PowerPoint's own *Create interactive
  slide* feature writes one, read from decks it made: Microsoft has not published that
  form, so a block may stop running one day and show its picture. Decks built this way
  opened and ran in PowerPoint for the web and for Mac; Windows and iPad were not tried.
  The block's source is one root element with its style and script, which the build makes
  into one self-contained document carrying the slide's colours, the deck's fonts and the
  style's tokens; nothing loads from outside. The picture is taken in Chrome or Edge, so a
  PPTX build now starts a browser for each new or changed block and takes under a second
  longer for each (11 blocks: 8.6 s against 1.5 s once the pictures are kept); what a block
  did then (a script error, a load from outside, a dialog) comes back with the build's
  warnings, naming the slide and the file. An import brings a block back as a block, its
  document byte for byte, where it used to become a still picture without a word; that
  covers blocks PowerPoint made. What is inside a block is not measured, spell-checked or
  translated by sdpm. When a block is worth making and how to write one are in the new
  `slide-json-interactive` guide. Local mode; the AWS stack builds it from the same code
  (redeploy SdpmRuntime) and was not tried.
