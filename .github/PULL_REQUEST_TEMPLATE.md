# Summary

<!-- What does this PR change, and why? -->

## Checklist

- [ ] `make all` passes (ruff + pytest)
- [ ] `ash scan --mode local --fail-on-findings` passes (see CONTRIBUTING.md)
- [ ] Docs updated if behavior/paths changed (README, docs/en, AGENTS.md)
- [ ] A `changelog.d/` fragment added for user-facing changes (`changelog.d/README.md`; not `CHANGELOG.md` itself)
- [ ] Commit messages follow Conventional Commits

## Testing

<!-- How was this verified? Unit tests, manual slide generation, deploy? -->

## Boundaries touched

<!-- Delete rows that don't apply -->
- [ ] `sdpm/templates/*.pptx` (base templates — normally do not modify)
- [ ] `sdpm/references/` (workflow dependency chain — see AGENTS.md)
- [ ] `infra/config.yaml` (deployment settings)

---

By submitting this pull request, I confirm that you can use, modify, copy, and redistribute this contribution, under the terms of your choice.
