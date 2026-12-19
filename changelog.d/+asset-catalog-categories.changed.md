- **Breaking: the built-in icon catalogs are tagged by category.** The tags of the built-in
  `aws` icons are the AWS category folders the icons come from (icons outside a category
  folder have no tag; the icon type moved to `type`), and the tags of the `material` icons are
  the 17 Material Symbols categories from the Google Fonts metadata. When that metadata cannot
  be fetched, material is installed without categories and the failure is recorded in
  `attrs.material.categories.error`; re-run
  `uv run python3 sdpm/scripts/download_material_icons.py` to fetch them. AWS labels drop the
  size and the Dark / Light parts of the file name. The catalogs carry an import record
  (`attrs.sdpm.importer`) and are re-installed once, on the next start and on the next
  SdpmData deploy. Migration: the tags of hand-placed manifests in the earlier format and of
  `extra_sources` are no longer matched by query words; they are `tag_filter` values. Put
  words that should still be searchable into `aliases` (format `sdpm-assets/2`). Local mode
  and the AWS stack (SdpmData, SdpmRuntime, SdpmWebUi).
