- **The MCP Apps deck viewer carries a Content-Security-Policy of its own.** A host that gave
  the view no policy left an HTML block free to load from the network and to send its frame to
  another site. The view now sets a `<meta>` policy (`mcp-view` in
  `sdpm/sdpm/engine/html/outer_page_csp.json`) that every block inherits, an imported complete
  document included; the documents themselves are not changed. The policy has no
  `'unsafe-eval'`, so a block that calls `eval` gets an error in the viewer. Local mode and the
  AWS stack (redeploy SdpmRuntime).
