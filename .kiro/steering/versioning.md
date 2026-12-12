<!-- PUBLIC: This file is git-tracked and visible in the public repository. -->

# Versioning

## Engine Version
- Single source of truth: `__version__` in `sdpm/sdpm/__init__.py`
- `sdpm/pyproject.toml` uses dynamic version, auto-read from `__init__.py`
- When changing version, edit `__init__.py` — **and `scripts/mcpb/manifest.json`**
  (the Claude Desktop bundle carries its own copy). The plugin manifests that used to
  hold further copies were removed with the plugin layer

## SemVer
- MAJOR: Breaking changes to Engine API (e.g., existing JSON no longer works)
- MINOR: New features, new slide patterns
- PATCH: Bug fixes
- While in 0.x, breaking changes may occur in MINOR releases
- The 1.0.0 release will signal API stability

## Release
- Milestone-based (manual decision)
- Tag when user-facing changes have accumulated
- Do not pre-assign version numbers to refactoring themes in roadmaps —
  name them "Theme N" and decide the tag at release time (a tag gated on
  e.g. E2E can be overtaken by the next theme, breaking the numbering)
- Breaking changes bump MAJOR once 1.0.0 is reached; while in 0.x they may
  ship in a MINOR release (consistent with the SemVer section above)
- While in 0.x, tool/API removals may ship without a deprecation period —
  breaking changes are announced in the CHANGELOG (with migration notes),
  not via in-product deprecation warnings. Revisit this policy at 1.0.0
- No release needed for internal-only refactoring
- Git tag format: `v{MAJOR}.{MINOR}.{PATCH}` (e.g., `v0.1.0`)

## Changelog
- `CHANGELOG.md` (Keep a Changelog format) is assembled from fragments: a PR with a
  user-facing change adds `changelog.d/+<slug>.<type>.md` (types `added` / `changed` /
  `removed` / `fixed` / `security`, the body is the entry's Markdown bullet as it should
  read; `changelog.d/README.md`) and does not edit `CHANGELOG.md`, so parallel PRs do not
  conflict there
- At release time `uv run towncrier build --version X.Y.Z` writes `## [X.Y.Z] - date`
  after `## [Unreleased]` and deletes the fragments; the summary paragraph and the
  "Upgrading from …" section are written by hand (`scripts/release/README.md#changelog`)
- CI (`.github/workflows/changelog.yml`) fails a PR without a fragment and a PR that
  adds a list item to `CHANGELOG.md`; the `skip-changelog` label and Dependabot PRs pass
  without one. The release PR (it adds the built entries and removes the fragments)
  carries the label
- Internal-only refactoring does not need an entry unless it breaks consumers
  (label the PR `skip-changelog`)
