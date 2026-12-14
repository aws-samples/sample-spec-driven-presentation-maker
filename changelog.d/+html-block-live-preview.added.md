- **The Web UI runs a PPTX slide's HTML blocks in its slide view.** A slide with an
  `htmlBlock` shows the block running over its box, moving and answering the mouse as in
  PowerPoint, instead of its picture. It runs the document the build put into the PPTX, in
  an iframe sandboxed to scripts only (on the AWS stack served from the bucket's own origin,
  like an HTML deck), while the slide is on screen and not being drawn; the grid of
  thumbnails keeps the pictures. Local and AWS stack (redeploy SdpmRuntime, SdpmWebUi and
  the Web UI).
