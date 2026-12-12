- **A pull request adds its CHANGELOG entry as a file in `changelog.d/`** instead of
  editing `CHANGELOG.md`, so pull requests no longer conflict there. The file is
  `+<slug>.<type>.md` (`added`, `changed`, `removed`, `fixed` or `security`) and holds the
  entry's bullet as it should read; at release time `uv run towncrier build` collects the
  files into the version's section. CI fails a pull request without one unless it is
  labelled `skip-changelog` or comes from Dependabot. How to write one:
  `changelog.d/README.md`. Contributors only; nothing changes for installs or the AWS stack.
