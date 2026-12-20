- **`app_action` has no `outline_edit` any more.** The deck viewer saves an outline edit
  with `save_outline` and then passes the diff to the chat, so the action that returned a
  diff and wrote nothing is gone. Only sdpm's own views call `app_action`; a view opened
  before the update shows an error when it sends an outline edit and works once it is opened
  again. Local mode and the AWS stack (SdpmRuntime).
