- **Stop no longer waits for compose_slides' own MCP calls.** compose_slides made its
  spec check (`check_specs`, which backs off 2-3 s on a transport error), its composer
  prompt fetch and the final `generate_pptx` build (tens of seconds) as blocking calls on
  the chat's event loop, so a Stop during one of them, and the chat's events, waited for
  the call to end. These calls now run on a worker thread: Stop ends the compose at once,
  the call in flight finishes alone with its result dropped, and no retry starts after the
  Stop. AWS stack: redeploy SdpmAgent.
