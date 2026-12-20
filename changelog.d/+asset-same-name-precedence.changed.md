- **An asset reference with a source takes your own source before a built-in one of the
  same name.** `assets:<source>/<key>` now resolves a source of yours (made in the Web UI,
  configured in `extra_sources` or placed by hand) before a built-in source of the same
  name, and falls back to the built-in one for keys yours lacks. Names without a source
  (`icons:x`) resolve as before. Local mode and the AWS stack (SdpmRuntime).
