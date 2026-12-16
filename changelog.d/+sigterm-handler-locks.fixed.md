- **A stopped AWS agent no longer hangs when SIGTERM lands inside a lock.** AgentCore's
  SIGTERM (StopRuntimeSession, an idle reclaim) runs on the main thread between two
  bytecodes. When it landed while that thread held a turn's stop event lock (a Stop from
  the Web UI) or the session runtime's loop lock (a prompt, widest on the first one), the
  handler waited for itself: the exit watchdog never started, the sessions and MCP clients
  were not closed, telemetry was not flushed, and the process hung until the platform
  killed it. The handler now only closes the write gate and starts the watchdog; the turns
  are stopped on a side thread. AWS stack: redeploy SdpmAgent.
