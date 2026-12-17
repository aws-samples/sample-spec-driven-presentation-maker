# Contributing Guidelines

Thank you for your interest in contributing to this project. Whether it's a bug report, new feature, correction, or additional documentation, we greatly value feedback and contributions from our community.

Please read [AGENTS.md](AGENTS.md) first for project structure, layer architecture, and conventions.

## How to contribute

1. Fork the repository
2. Create a branch with a conventional prefix (`feat/...`, `fix/...`, `docs/...`, `refactor/...`)
3. Make your changes
4. Verify locally: `make all` and `ash scan --mode local --fail-on-findings`
5. Commit with a [Conventional Commits](https://www.conventionalcommits.org/) message (`feat: ...`, `fix: ...`, `docs: ...`, etc.)
6. Push and open a Pull Request

CI runs ruff, pytest, and ASH (security scan) on PRs. On a PR from a fork, CI does not start by itself: a maintainer approves the run first, so "waiting for approval" is normal. Failing checks block merge. A maintainer merges through the merge queue, which runs the same checks on the PR on top of `main` (and any PRs queued ahead of it), so you do not need to keep your branch up to date with `main`; resolve conflicts when there are any.

## First contribution

1. Pick an Issue labeled [`good first issue`](https://github.com/aws-samples/sample-spec-driven-presentation-maker/labels/good%20first%20issue) and comment that you are taking it.
2. Check locally: `uv sync`, then `make all`.
3. For a user-visible change, add a changelog fragment, `changelog.d/+<slug>.<type>.md` ([changelog.d/README.md](changelog.d/README.md)), instead of editing CHANGELOG.md: a bold one-line summary with the Issue number, a short plain description, and where it applies (for example `Local mode and the AWS stack (SdpmRuntime)`). Internal-only changes need no entry; a maintainer labels the PR `skip-changelog`, which the changelog check accepts in place of a fragment.

The `blog:*` label check is for maintainers. You can ignore it if it fails.

## Development setup

This repo uses `uv` — do not call `python` directly. The root `pyproject.toml` is a uv workspace (`sdpm`, `servers/local`, `servers/remote`, `agent`, `api`) with one lock, `uv.lock`, for all of them. Its dev group installs every member, so the tests run against the versions each surface ships. After editing any member's dependencies, run `make lock` (`uv lock`) and commit `uv.lock`.

```bash
# Install dev dependencies (ruff, pytest, and every member's runtime deps)
uv sync

# Run all checks (lint + tests)
make all

# Individual targets
make lint     # ruff check
make test     # pytest
make format   # ruff format (write changes)
```

For web-ui / infra TypeScript changes, use `npm ci` in the respective directory.

When you change a role document, a guide, a prompt or a tool description, check how much text it puts in front of the model: `uv run python scripts/context_size.py` prints chars, bytes and approximate tokens per session (for example, Local MCP orchestrator = instructions + tool definitions + the `start_presentation` payload). CI writes the same table, with +/- against the base commit, to the job summary of the `python` job. At equal quality, shorter wins.

The [Developer guide](docs/en/developer-guide.md) covers working from a checkout next to an installed release (`make register-dev`, `npm run dev:local`) and deploying with the CDK.

## Security scanning

Before opening a PR, run the [AWS Automated Security Helper](https://github.com/awslabs/automated-security-helper) locally to catch findings early:

```bash
# One-time install (recommended as an alias)
alias ash="uvx git+https://github.com/awslabs/automated-security-helper.git@v3"

# Scan
ash scan --mode local --fail-on-findings
```

CI runs the same scan with `--fail-on-findings`, so local failures will also fail CI.

## Code style

- All public functions must have docstrings (purpose, args, returns)
- Type hints on all function signatures
- Non-obvious code must be commented
- No silent fallback to default values — fail loudly
- Named parameters preferred over positional
- File header: `# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.` + `# SPDX-License-Identifier: MIT-0`
- For non-security hash usage (e.g. content deduplication with md5), add `usedforsecurity=False` to satisfy bandit B303

## Which layer to modify

The engine in `sdpm/sdpm/` is the single source of truth for business logic. Prefer extending the engine over duplicating logic in `servers/local/`, `servers/remote/`, or `agent/`. See [AGENTS.md](AGENTS.md) and the layering rules for details.

## Reporting bugs / feature requests

Use the GitHub issue tracker for bugs and feature requests. Include repro steps and environment details where relevant.

## Security issue notifications

If you discover a potential security issue in this project, notify AWS/Amazon Security via our [vulnerability reporting page](http://aws.amazon.com/security/vulnerability-reporting/) instead of filing a public GitHub issue.

## Licensing

See the [LICENSE](LICENSE) file for our project's licensing. We will ask you to confirm the licensing of your contribution: include this sentence in your pull request description (the pull request template already contains it).

> By submitting this pull request, I confirm that you can use, modify, copy, and redistribute this contribution, under the terms of your choice.

A CI check (`Contributor statement`) fails while the sentence is missing. Edit the description to add it and the check runs again.
