- **Bare asset names resolve built-in assets before hand-placed ones.** A reference by
  name only (`icons:logo`, `assets:logo`, `logo`) now looks in `extra_sources`, then the
  built-in sources, then the legacy `icons/` directory, and only then in hand-placed
  sources under `<user-config>/assets/`; before, hand-placed sources came before the
  built-in ones. A bare name never resolves an asset added in the Web UI: refer to those as
  `assets:<source>/<key>`. The remote server's `search_assets` now answers in the same
  shape as the local one (`results` with `matches`, or `sources` for empty `queries` with no
  filters, a `listing` with filters). Local mode and the AWS stack (SdpmRuntime).
