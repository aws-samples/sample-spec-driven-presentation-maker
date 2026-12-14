- **Breaking: built-in styles and templates are hidden instead of pinned.** Pinning a style
  is gone. On the Styles and Templates pages a built-in now has a hide button (with Undo in
  the notice that follows); a hidden one leaves the `/` picker, the deck's style and template
  pickers and every list the agents read (`list_styles`, `list_templates`,
  `start_presentation`, `start_style`), and "Hidden (N)" beside the section brings it back.
  It still works by name. The last style or template you can see cannot be hidden.
  `list_styles` lost its `include_all` argument and its `other_styles` / `hint` fields, and
  the CLI `list_styles` its `--all`. Existing pins are no longer read: everything shows until
  you hide something. Local mode and the AWS stack (SdpmData, SdpmRuntime, SdpmWebUi, Web UI).
