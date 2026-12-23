- **Claude Opus 5.6 and Sonnet 5.6 no longer fail on later turns.** The agent's system
  prompt no longer carries the current time, so it stays the same for the whole
  conversation; the time now goes with each turn's input instead (a wake turn that
  delivers a compose result included), and the chat history the Web UI shows leaves it
  out. Before, once the minute changed between two turns, every request with an earlier
  thinking block failed with "The provided request is not valid", and a background compose
  left a deck with titles only. Opus 5.6 and Sonnet 5.6 also ask Bedrock to drop a stale
  thinking block instead of failing (`drop_block`). Diagnosis and the `drop_block` part by
  @okamoto-aws (#926). The AWS stack (SdpmAgent, SdpmApi).
