- **HTML blocks run in the deck viewer of MCP Apps clients.** The deck viewer (`show_deck`,
  `check_specs`) drew each `htmlBlock` of a PPTX slide as its picture. It now runs the block
  over its box, as the Web UI's slide view does: a slider moves and an animated figure plays
  in the chat. A block runs while its slide is the one shown and starts over when the reader
  comes back to it; full screen leaves it in the state it was in. Each block is in a frame
  sandboxed to scripts only. A slide keeps the pictures of its blocks where the client passes
  the view no tool calls, where it changes a document on its way to the view (the view says
  so under the slide), and where the slide's blocks are larger than 4 MB together. A view is
  served by the MCP server, so an existing install shows this once that server is updated and
  the view is drawn again. Local mode and the AWS stack (SdpmRuntime).
