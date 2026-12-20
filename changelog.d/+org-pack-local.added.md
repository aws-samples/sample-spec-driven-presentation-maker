- **Organisation packs on this machine.** `sdpm org install <zip>` checks a pack and makes
  it this machine's organisation pack in the user config's `org/` folder; `sdpm org remove`
  takes it away, `sdpm org status` shows it and `sdpm org check <dir|zip>` checks a pack
  without installing it. A zip that fails the checks leaves the installed pack as it was. A
  pack folder you keep yourself (a git working copy) is read when `org_dir` in `config.json`
  names it by its full path; the styles, templates and assets its checks leave out are not
  used. The pack's styles and templates appear in `list_styles`, `list_templates`,
  `start_presentation` and `start_style` as `kind: "org"`, its assets in `search_assets`
  with `owner: "org"`, and decks use them. The items its `policy.yaml` hides leave those
  lists and search but still build by name, and its default style and template come first
  with `default: true`. Your own asset sources and styles cannot take an organisation name.
  You can now hide organisation styles and templates as you hide built-in ones.
  `sdpm doctor` reports the pack's problems. The Web UI pages for the pack come in a later
  release. Local mode.
