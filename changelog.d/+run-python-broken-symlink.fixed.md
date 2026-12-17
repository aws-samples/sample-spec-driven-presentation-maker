- **`run_python` no longer stops on a broken symlink in a deck (#824).** A link in
  `slides/` or `includes/` whose target was missing made `run_python` fail with a bare
  `FileNotFoundError` before the code ran. Such links are now skipped and named under
  `warnings.brokenLinks` in the result. Local mode.
