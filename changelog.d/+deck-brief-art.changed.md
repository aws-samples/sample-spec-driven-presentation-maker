- **The deck's Brief and Art direction tabs are drawn by the deck surface.** The brief has a
  list of its headings, beside the text when the preview is 761 px or wider and above it
  otherwise; pressing one scrolls there. Its headings are smaller (the title 30 → 20 px, a
  section 18 → 16 px), a line an agent wrapped joins without a space in Japanese, and a link
  opens in a new tab. The art direction's sample slides and the style previews are drawn in
  frames with no scripts and no same-origin access (`sandbox=""`), and the style gallery has
  three columns when the preview is 1024 px or wider and two otherwise (the window's width
  decided before, so an open chat now gives two). A template card shows its name, description
  and whether it is your own, without the strip of its theme colours. The tab is now named
  "Art direction". "No brief yet" and "No art direction yet" are shown when there is none and
  the agent is not working. Local mode and the AWS stack
  (Web UI via `scripts/deploy_webui.sh`).
