- **An asset's intended background can be `both`.** `background` in an `sdpm-assets/2`
  manifest takes `dark`, `light` or `both` (made for either background); an asset without one
  has not been decided. `search_assets`' `theme_filter="dark"` returns assets for dark and for
  both backgrounds, `"light"` likewise, and assets without a background are still returned.
  The built-in AWS catalog marks every icon that has no dark / light pair `both`, as AWS
  designs those icons for both backgrounds; the paired ones stay `dark` / `light`. Catalogs
  from v0.21.1 and earlier are re-installed once and get `both` on their own. An AWS catalog
  already in the `sdpm-assets/2` format is not re-installed, so its unpaired icons keep no
  background (search results are the same either way): rebuild it with
  `uv run python3 sdpm/scripts/download_aws_icons.py` in the checkout (`~/.sdpm/checkout` for
  an installed copy), or delete `sdpm/assets/aws` before deploying SdpmData. In the Web UI's
  import tray and asset detail panel the background is two buttons, dark and light, that
  toggle on their own: both pressed saves `both`, neither saves none. An engine built between
  the `sdpm-assets/2` format and this change reads `both` as no background, so the asset is
  returned for either `theme_filter`, and logs the dropped value as a manifest problem; the
  Web UI's API of such a build answers 400 to `both`. Local mode and the AWS stack
  (SdpmData, SdpmRuntime, SdpmWebUi, Web UI via `scripts/deploy_webui.sh`).
