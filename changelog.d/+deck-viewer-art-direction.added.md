- **The deck viewer has an Art direction tab.** Its tabs are the Web UI's four steps, Brief,
  Art direction, Outline and Slides. The new one shows the deck's style
  (`specs/art-direction.html`) as its numbered sample slides, drawn as the style gallery
  draws a style's slides: a grid that scrolls in the tab in a chat column, a page of larger
  slides from 1024 px wide. It only shows the style; choosing one stays with the style
  gallery (`list_styles`) and the agent. A viewer left open draws another style by itself
  once it is applied. The tab also names the template the deck uses, and a style file that
  is there and cannot be read says so. The app-only `app_action` tool gains the action
  `art_direction`, and its `deck` result an `art_direction` stamp and the `template` name. With a fourth tab the tabs are icons
  wherever their words and the toolbar no longer share a row: the view measures the row, so
  this holds with any font.
  Local mode and the AWS stack (SdpmRuntime).
