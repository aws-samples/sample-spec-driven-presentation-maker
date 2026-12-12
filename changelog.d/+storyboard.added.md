- **A storyboard: one still frame per click.** `storyboard()` (CLI: `storyboard <deck>`)
  derives the state after each click from the animation catalog and renders it, so a build
  can be inspected. The ordinary preview draws every element where it is authored, which is
  exactly why it cannot show build order: an element revealed too early, never revealed, or
  hidden at the end of its own build all look correct in it. Each frame carries notes for
  what a still cannot show — an emphasis that returns to where it started, a path that
  leaves and comes back. `generate` also reports `animated_slides`, and a text build that
  cannot survive the file format is now warned about at build time rather than silently
  flattened.
