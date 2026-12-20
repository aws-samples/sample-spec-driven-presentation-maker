- **Breaking: style and template listings call the built-in / own field `kind`, not
  `source`.** Each entry of `list_styles`, `list_templates`, `start_presentation`'s
  `templates` and `start_style`'s `styles` now carries `kind: "builtin" | "user"` where it
  carried `source`; so do the Web UI's `GET /styles`, `GET /styles/<name>` and
  `GET /templates` (cloud API and Local routes) and the CLI's `list_templates` (`[builtin]`
  / `[user]` is printed as before). The values and the order are unchanged. Asset listings
  keep `source` (the source's name) and `owner`. A script that read `source` from a style or
  template entry reads `kind` instead. Local mode and the AWS stack (SdpmRuntime, SdpmWebUi,
  Web UI).
