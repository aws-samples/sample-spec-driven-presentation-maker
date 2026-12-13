- **A run_python preview no longer loses its icons when the next call finishes first.**
  Each remote build used to point the process-wide asset lookup at its own temporary copy
  of the icons and delete that copy when it ended. A run_python's previews and live-preview
  compose run in the background for a few seconds, so when the next run_python or
  generate_pptx on the same server ended first, the earlier render looked for its icons in
  a deleted directory and failed with `Missing assets`. Now each call resolves icons
  against its own copy (`assets_dir_scope`), and its background job keeps that scope.
  AWS stack: redeploy SdpmRuntime.
