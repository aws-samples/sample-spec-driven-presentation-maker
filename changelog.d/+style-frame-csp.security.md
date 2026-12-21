- **A style's HTML loads nothing from outside wherever it is shown.** Every frame that shows a
  style (the Web UI's styles page, the deck page's Art direction tab and the chat's style picker;
  the MCP Apps style gallery and the deck viewer's Art direction tab) now opens its document with
  a Content-Security-Policy of its own (`style-frame` in
  `sdpm/sdpm/engine/html/outer_page_csp.json`): no script, no request of any kind (styles
  inline, images and fonts as `data:` only), no `<base>`, no form. Before, a style shown in the
  Web UI could make the browser fetch stylesheets, images and fonts from any site. A style
  cannot loosen the policy, however its markup is written. The bundled styles load nothing from
  outside and look the same. The MCP Apps style gallery also carries the views' own policy
  (`mcp-view`).
  Local mode and the AWS stack (redeploy the Web UI and SdpmRuntime).
