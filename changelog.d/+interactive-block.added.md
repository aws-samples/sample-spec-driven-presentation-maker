- **A PPTX slide can hold a block of HTML that runs in PowerPoint: the `interactive`
  element** (experimental). `{"type": "interactive", "src": "includes/latency.html", "x": …}`
  puts on the slide a part that the audience's input or the presenter's operation changes;
  where it cannot run (iPhone, Android, a PDF, a print, sdpm's preview) a picture of it
  shows. It is written the way PowerPoint's *Create interactive slide* feature writes one,
  a form Microsoft has not published, so a block may one day show only its picture. Opened
  and ran in PowerPoint for the web and for Mac; Windows and iPad were not tried. A block
  can be moved and resized in PowerPoint, and the hand-edit diff brings its new box back
  apart from the size its HTML is laid out at (`stageWidth`, `stageHeight`). A build takes
  the picture in Chrome or Edge, under a second for each new or changed block. An import
  brings a block back as a block. See the `slide-json-interactive` guide. Local mode; the
  AWS stack builds it from the same code (redeploy SdpmRuntime) and was not tried.
