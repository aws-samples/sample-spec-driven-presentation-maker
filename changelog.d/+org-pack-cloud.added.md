- **Organisation pack in the AWS stack.** The organisation's styles, templates, color themes
  and asset sources, read from `org/` in the resource bucket, appear in the Web UI API and
  in the remote MCP tools (`list_styles`, `list_templates`, `apply_style`, `analyze_template`,
  `search_assets` and the builds) between the user's own items and the built-ins: a user's
  item of the same name wins, the organisation's wins over a built-in. The pack's policy
  hides built-in or organisation items and sets the default style, template and theme, which
  come first in the lists. `GET /org-pack` returns the pack's name, version, defaults and
  themes. Creating or renaming a user style or template to an organisation name is refused
  with `409 name_reserved`, and `run_style_python` does not save over an organisation style.
  A newly deployed pack is picked up within about 15 seconds. AWS stack (SdpmRuntime and
  SdpmWebUi); the pack itself is deployed by the SdpmOrg stack (a later release).
