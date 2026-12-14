- **A Stop during a compose's retry backoff now ends it as cancelled.** When the spec
  check (`check_specs`) or the final build (`generate_pptx`) hit a transport error and
  the Stop landed while it waited to retry, the compose could end before the Stop's
  cancel ran: the task failed with "check_specs not called: the work was stopped", or
  the report read `status: completed` with a `build_error`. Both now give the cancelled
  report. AWS stack: redeploy SdpmAgent.
