- **HTML decks: builds that start together no longer fail on an empty template cache**
  (#805). When several `run_python` calls built an HTML deck at once and its template was
  not converted yet, one of them could come back with `html_error` (`FileNotFoundError`).
  Local mode and the AWS stack (SdpmRuntime).
