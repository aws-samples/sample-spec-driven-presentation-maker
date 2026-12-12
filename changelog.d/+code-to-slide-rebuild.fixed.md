- **`code_to_slide` rebuilds the PPTX when it rewrites an include.** A slide that already
  used `includes/<name>.json` kept the old code in the downloadable PPTX and its previews
  until some other edit rebuilt the deck. The tool now rebuilds the PPTX the way a
  `run_python` write does. Local mode and the AWS stack (SdpmRuntime).
