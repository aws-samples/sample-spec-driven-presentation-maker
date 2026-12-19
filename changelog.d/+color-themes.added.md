- **Colour themes in the Web UI.** Settings → Appearance now has two settings: Brightness
  (light, dark, system; the former "Theme") and Colour theme, with four themes: Navy + Orange,
  Violet, Monochrome and Gruvbox-inspired (the Gruvbox palette with a red of its own), each in
  a light and a dark form. The choice is kept in the
  browser and applied before the first paint. A theme is a JSON file of colour values
  (`sdpm/sdpm/knowledge/themes/builtin/`): the 74 colour tokens are derived from the few roles
  it states and checked for contrast (4.5:1 for text, 3:1 for shapes) and for the "here"
  colour staying apart from the colours that carry a meaning.
  `uv run python -m sdpm.knowledge.themes check <file.json>` runs the same checks on any theme
  file. Local mode and the AWS stack (Web UI).
