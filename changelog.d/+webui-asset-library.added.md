- **Assets page and your own assets in the Web UI.** A new Assets page lists every asset
  source (your own, built-in and, in Local mode, hand-placed ones) with its assets, a
  preview and the reference to copy, and a search box that shows what the agent's
  `search_assets` finds. Drop files, folders or ZIP files anywhere on the page, paste an
  image, or use Add assets: each SVG, PNG or JPEG (up to 5 MB, 500 per import) waits in a
  tray where you set its name, tags, description and source, one by one or in bulk, before
  it is checked and saved. The kind (icon, logo, photo, illustration, diagram) and the
  intended background (dark, light or both) can be chosen in the tray and in the detail panel.
  An SVG with scripts is refused; comments, metadata and links to
  external images are removed from it.
  The agent finds your assets through `search_assets` and places them as
  `assets:<source>/<name>`. Every source has a switch: a disabled source leaves the agent's
  search, and decks that already use it keep showing it. Your own assets can be renamed,
  retagged and deleted. Local mode and the AWS stack (SdpmRuntime, SdpmWebUi, Web UI via
  `scripts/deploy_webui.sh`).
