- **Asset manifest format `sdpm-assets/2`.** An asset `manifest.json` now names its format
  (`"format": "sdpm-assets/2"`) and keeps its assets in an object keyed by reference key, each
  with `file`, `name`, `description`, `tags`, `aliases`, `kind`, `background`, `aspectRatio`,
  `recolor`, `license`, `creditText`, `copyrightHolder` and vendor values under `attrs`. The
  format is published as a JSON Schema
  (`sdpm/sdpm/knowledge/assets/sdpm-assets-2.schema.json`). Earlier manifests are still read.
  The engine no longer guesses from names: `search_assets`' `theme_filter` follows an asset's
  `background` (hand-placed sources in the earlier format are not narrowed by it), and search
  no longer ranks AWS service icons first. What AWS's file names mean (categories, types,
  `_Dark` / `_Light`) is read by a per-vendor importer that the download scripts run. The
  built-in icon catalog is re-installed once in the background on the first start, and by
  `sdpm update` during the update; the icon files are the same as before.
  `scripts/upload_assets.py` writes the new format and uploads nothing when a key or file
  would be skipped by the engine. Sessions started before the update (open MCP clients and
  `sdpm webui`) do not find the built-in icons until they are restarted. An earlier release
  reads the new built-in catalog as empty and does not re-install it when `extra_sources` or
  hand-placed sources exist. Local mode and the AWS stack (SdpmRuntime, SdpmWebUi).
