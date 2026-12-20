- **The deck page is one deck surface: tabs with icons, no tab switch while you edit, and
  loading and failure states.** The four tabs (Brief, Art direction, Outline, Slides) show an
  icon and their word, a check mark once a spec is written, and the Slides count (`done/total`
  while some previews are missing); on a narrow surface only the icons stay. The tab still
  follows the agent (a spec written, the phase changing, the first slide), but not while you
  edit the outline, draw or drag a comment, or type in the surface: the tab it would have
  opened gets a dot, which goes when you open it. A deck with slides opens on the Slides tab
  in Local mode too, and the deck's operations (open, download, present, PDF) show on every
  tab. While a deck is read the surface says "Loading the deck…"; a deck that cannot be read
  says so after about 13 seconds, with the reason and Reload. On a phone, the chat tab keeps
  your unsent outline edits. Notices and the tray's "Change requested" line are read out by
  screen readers from live regions that are always there. Web UI: Local mode and the AWS
  stack's Web UI (via `scripts/deploy_webui.sh`).
