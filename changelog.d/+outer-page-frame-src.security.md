- **A deck or HTML block framed in the Web UI can no longer send its frame to another site.**
  A policy inside a document cannot stop the document navigating itself, so a slide script or
  an imported block could replace the player or the slide view with another site's page. The
  Web UI pages now carry a Content-Security-Policy whose `frame-src` names only where decks
  and blocks are served from (`sdpm/sdpm/engine/html/outer_page_csp.json`); the documents
  themselves are not changed. Present, which opens a deck in its own tab, is not covered yet. Local mode (rebuild
  the Web UI: `sdpm update`) and the AWS stack (redeploy SdpmWebUi).
