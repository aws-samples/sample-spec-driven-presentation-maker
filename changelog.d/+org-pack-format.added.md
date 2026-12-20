- **Organisation packs can be checked and built.** A pack is a folder or a zip of one with
  `pack.yaml` (name and version), an optional `policy.yaml` (built-in or pack items to hide,
  and the default style, template and theme) and the organisation's `assets/`, `styles/`,
  `templates/` and `themes/`. `uv run python -m sdpm.knowledge.orgpack check <dir|zip>`
  prints every problem and notice and exits 0 when the pack passes, 1 when it does not, and 2
  on a wrong command line; `build <src> <out>` writes the checked pack. A pack can come from
  outside the organisation, so the checks refuse zip paths that leave the pack and links,
  YAML anchors and tags, style scripts and external loads, pptx macros and external links,
  and write SVGs sanitised. A pack style's `<style>` takes no attributes, and its sheet may
  not use `<` or `&`, so CSS nesting with `&` is refused. A theme must pass the same checks
  as the bundled themes.
  `python -m sdpm.knowledge.themes check` now also refuses a theme whose hairlines
  disappear (under 1.10:1 against the surfaces under them). Nothing reads a pack yet:
  installing and deploying one come in later releases.
