- **Translucent greys in the Web UI no longer take a pink cast.** A grey drawn see-through
  or mixed with another grey (the Outline tab's pinned toolbar and the keyboard help under
  it, a chosen answer in the hearing card, tag suggestions; in the light theme also inline
  code in the chat and the hover and focus outlines of the outline's fields) was mixed in a
  colour space with a hue angle. A grey has no hue there and landed on red, so the surface
  came out pinker than the page behind it. These mixes now keep the grey's own tint: the
  toolbar goes from `#f8f6f6` to `#f7f6f4` in the light theme and from `#100e0e` to
  `#0f0e0c` in the dark theme. Local mode and the AWS stack (Web UI).
