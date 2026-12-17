- **The Web UI pages report what they load outside a known list.** Next to the enforced
  `frame-src`, the pages now send `Content-Security-Policy-Report-Only` (`web-ui-report-only`
  in `sdpm/sdpm/engine/html/outer_page_csp.json`): scripts, styles, fonts and connections
  from the page itself and, on the AWS stack, the REST API, Cognito, AgentCore and the deck
  bucket; images also as `data:` and `blob:`; no plugins, no `<base>`. Nothing is blocked:
  the browser writes a report to its console, so a later release can enforce the policy.
  Local mode (rebuild the Web UI: `sdpm update`) and the AWS stack (redeploy SdpmWebUi).
