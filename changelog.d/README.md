# Changelog fragments

Each pull request with a user-visible change adds one file here instead of editing
[CHANGELOG.md](../CHANGELOG.md). Two pull requests never write to the same file, so they
do not conflict. At release time `towncrier build` turns the fragments into the version's
section of CHANGELOG.md and deletes them ([release procedure](../scripts/release/README.md#changelog)).

## Name

`+<slug>.<type>.md`, for example `+scatter-charts.added.md`.

- `<slug>`: a few words from the branch or the change, in letters, digits and `-`. It only
  has to be unique in this directory.
- `<type>`: the CHANGELOG heading the entry goes under.

| Type | Heading |
|---|---|
| `added` | `### Added` |
| `changed` | `### Changed` (a breaking change starts its summary with `Breaking:`) |
| `removed` | `### Removed` |
| `fixed` | `### Fixed` |
| `security` | `### Security` |

A change that needs entries under two headings adds two fragments.

## Content

The entry exactly as it would appear in CHANGELOG.md: one Markdown bullet with a bold
one-line summary (and the Issue number), a short plain description, and where it applies
(for example `Local mode and the AWS stack (SdpmRuntime)`). Wrap lines and indent
continuation lines and sub-bullets by two spaces, as CHANGELOG.md does. The build copies
the text as written and adds nothing to it.

```markdown
- **Scatter charts** (`chartType: "scatter"`, #622). A scatter chart takes no categories:
  each series carries `points: [[x, y], ...]`. Local mode and the AWS stack (SdpmRuntime).
```

The "Upgrading from …" section of a release is written by hand when the release is cut,
so a fragment holds no upgrade steps of its own; say in the pull request what the release
has to tell users to do.

## Preview

```bash
uv run towncrier build --draft --version 0.0.0
```

## The check

CI (`.github/workflows/changelog.yml`) fails a pull request that adds no fragment, and one
that adds a list item to CHANGELOG.md. Editing an existing fragment does not count as
adding one. An
internal-only change (tests, CI, refactoring, docs) needs no entry: a maintainer adds the
`skip-changelog` label and the check passes. The release pull request carries the same
label. Dependabot's pull requests are not checked.
