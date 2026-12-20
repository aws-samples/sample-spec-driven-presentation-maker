- **Status colours are readable in the light scheme.** In the Web UI's light scheme the error
  red was 3.3:1 against the page (2.7:1 where the lighter red was used for text) and the
  warning, success and info text colours were between 1.65:1 and 3:1. Every theme's status
  text now reaches 4.5:1 on the page, on cards and on the chat panel, and on the faint tint of
  its own colour it sits on; in Monochrome the light error red is `#ac0019`. The words of an
  error toast (Styles, Templates, Assets) follow the same red, where they were a pale red that
  could not be read in the light scheme. Inline code in a chat message and the "Recommended"
  badge of a question card are held to 4.5:1 as well, and so are the words of a soft button
  (Create on Prompts, Save in a preset or an asset, "Edit with AI" on a style, the default
  badge of the model picker), which take a darker or lighter form of the theme's "here"
  colour. The chevron of the model picker and the "Custom" label of a style or a template are
  no longer thinned. The reds are one family per scheme: in Monochrome's dark scheme the two
  lighter and stronger reds become `oklch(0.65 0.2 25)`, the red its errors already had, for
  fills and lines, and `#ff706a` for words. Local mode and the AWS stack (Web UI).
