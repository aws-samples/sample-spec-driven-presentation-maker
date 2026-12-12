- **A steer from an older chat tab no longer puts its expired token back.** A session's MCP
  requests use the token of the latest message, and each tab sends the token it connected
  with. So when a user had two tabs on one session and the older tab steered after its token
  expired, the session's MCP requests went out with that token and were refused (401) until
  a tab sent a fresh one. Now the session keeps the token that expires last (`exp`), and a
  token whose `exp` is missing or unreadable never replaces one that has an `exp`.
  AWS stack: redeploy SdpmAgent.
