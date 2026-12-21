- **Slide counts in the compose card, and named text fields.** The chat's compose card says
  "Composed 1 slide" (and "1 slide in production", "0 of 1 slide created") instead of
  "1 slides". The comment tray's note, the chat input and the hidden field that sizes growing
  text boxes carry a `name`, so Chrome DevTools no longer reports "A form field element should
  have an id or name attribute" in the deck viewer or the Web UI. The Web UI and the MCP Apps
  deck viewer, Local mode and the AWS stack (SdpmRuntime, Web UI via `scripts/deploy_webui.sh`).
