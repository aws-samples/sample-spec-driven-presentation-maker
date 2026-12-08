# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""Every published name this release removes is recorded with what replaces it.

Three published surfaces change at once — two payload keys, a tool's return shape and a
guide's name — and a caller only finds out from the CHANGELOG. So the entry is checked
rather than trusted: each removal has to appear beside its replacement in `## [0.20.0]`, the
release that made them.
"""

import re
from pathlib import Path

import pytest

CHANGELOG = Path(__file__).resolve().parents[1] / "CHANGELOG.md"


@pytest.fixture(scope="module")
def unreleased() -> str:
    """The `## [0.20.0]` section (the release these removals shipped in), up to the next `## ` heading."""
    text = CHANGELOG.read_text(encoding="utf-8")
    start = text.index("## [0.20.0]")
    rest = text[start + len("## [0.20.0]"):]
    end = rest.find("\n## ")
    return rest if end == -1 else rest[:end]


class TestRemovalsAreRecorded:
    @pytest.mark.parametrize("removed", ["static.slide_spec", "static.deck_spec"])
    def test_both_payload_keys(self, unreleased: str, removed: str) -> None:
        assert removed in unreleased

    def test_their_replacement(self, unreleased: str) -> None:
        assert "read_guides" in unreleased
        assert "workflow document" in unreleased

    def test_the_two_keys_no_release_carried_are_recorded_as_design_not_as_removals(
        self, unreleased: str
    ) -> None:
        """`always` and `must_read` came with #690, which was closed unmerged.

        No release has either — neither name appears anywhere under `v0.19.0`, and `main`
        does not carry them — so a caller has nothing to migrate and a Breaking note about
        them describes a "before" nobody had. They belong to what this release adds, a role
        naming its own mandatory guides, so the Added section is where they are named.
        """
        added = unreleased.split("### Changed")[0]
        changed = unreleased.split("### Changed")[1].split("\n### ")[0]
        for key in ("must_read", "always"):
            assert key in added, key
            assert key not in changed, key
        assert "no `always` frontmatter key and no `must_read` payload key" in added

    def test_the_tools_old_and_new_return_shapes(self, unreleased: str) -> None:
        assert '{"documents": [{"name", "content"}]}' in unreleased
        assert '{"guides_text": str}' in unreleased

    def test_the_deleted_guide(self, unreleased: str) -> None:
        assert "`setup` is deleted" in unreleased

    def test_no_other_published_guide_name_is_removed(self, unreleased: str) -> None:
        """An earlier revision renamed `storytelling-vocabulary`; the entry has to say it did not.

        A reader of this section counts the guide names it mentions and assumes each one is
        going away. `setup` is the only one. `storytelling-vocabulary` is named here because
        it becomes mandatory reading, so the entry states that its name, text and
        description are the ones the release already shipped.
        """
        changed = unreleased.split("### Changed")[1].split("\n### ")[0]
        assert "Every other published guide name is unchanged" in changed
        assert "is now `story-line`" not in unreleased

    def test_every_breaking_note_is_a_surface_some_release_carried(self, unreleased: str) -> None:
        """A Breaking note is a migration instruction, so it has to name a published surface.

        `v0.19.0` carries three of them: the `static.slide_spec` / `static.deck_spec` payload
        keys, `read_guides` returning `{"documents": [...]}`, and the guide `setup`. It
        carries no `listing` key, no `list_guides` and neither `always` nor `must_read`, so
        those changes are additions, not removals.
        """
        headlines = re.findall(r"\*\*Breaking: (.+?)\.?\*\*", unreleased, re.S)
        assert len(headlines) == 3, headlines
        joined = " ".join(headlines)
        for surface in ("static.slide_spec", "read_guides", "`setup`"):
            assert surface in joined, (surface, headlines)


class TestTheFeatureIsRecorded:
    def test_the_collection_is_described(self, unreleased: str) -> None:
        assert "one collection" in unreleased
        assert "list_guides" in unreleased

    def test_the_new_guides_are_named(self, unreleased: str) -> None:
        assert "`verify`" in unreleased
        assert "`writing-a-guide`" in unreleased

    def test_the_tag_vocabulary_is_listed(self, unreleased: str) -> None:
        from sdpm.knowledge.reference import TAGS

        assert [tag for tag in TAGS if f"`{tag}`" not in unreleased] == []


class TestNoStaleDescriptionSurvives:
    def test_nothing_still_says_start_presentation_returns_the_deck_spec(self, unreleased: str) -> None:
        # The deck-json-spec entry of this same section described the key this release removes.
        assert "returns it as `static.deck_spec`" not in unreleased

    def test_every_mention_of_a_removed_key_says_it_is_gone(self, unreleased: str) -> None:
        # "no longer returns static.slide_spec" is the only shape allowed; a line that names
        # the key as something a caller still gets would be describing the old release.
        mentions = [
            line for line in unreleased.splitlines()
            if "static.slide_spec" in line or "static.deck_spec" in line
        ]
        assert mentions, "the removal has to be recorded at all"
        for line in mentions:
            assert "no longer" in line or "removed" in line, line
