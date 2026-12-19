- **The style gallery and the deck viewer are a page on a wide screen.** From 1024 px wide
  the views lay out as the Web UI's pages do: the gallery is a centred column of every style
  under "My styles" and "Built-in styles", and the deck viewer puts the thumbnails in a rail
  beside a slide of at most 1280 px, with Brief and Outline in a centred reading column.
  Narrower, nothing in the gallery scrolls inside it any more: it shows the first two rows
  of cards (or of one style's slides) and "Show all (n)", which grows the view to the rest. A
  host that sends no colours gets the Web UI's palette, read from the same file as the Web
  UI's (`tokens.css`), and the host's own page shows through behind the view. The thumbnail
  strip scrolls to the slide on the stage. The `ui://` resources declare the display modes
  they support.
  Local mode and the AWS stack (SdpmRuntime).
