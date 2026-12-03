# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""Guide metadata: the frontmatter grammar, the tag vocabulary, the name rule, the cap.

``guide_meta`` is the one parse behind every guide surface, so its diagnostics are
pinned category by category: an invalid guide must be reported, never silently degraded.
"""

import re
from pathlib import Path

import pytest

from sdpm.knowledge.reference import (
    BUNDLED_GUIDES_DIR,
    GUIDE_MAX_BYTES,
    GUIDE_RESULT_BUDGET,
    TAGS,
    guide_meta,
    is_guide_name,
    is_style_name,
)


def guide(front: str, body: str = "Body line.\n") -> str:
    return f"---\n{front}\n---\n\n{body}"


class TestVocabulary:
    def test_tags_are_exactly_the_seven(self):
        assert TAGS == (
            "orchestrator",
            "composer",
            "composer-pptx",
            "composer-html",
            "style",
            "translate",
            "management",
        )

    def test_bundled_dir_is_the_guides_directory(self):
        assert BUNDLED_GUIDES_DIR.name == "guides"
        assert BUNDLED_GUIDES_DIR.is_dir()

    def test_the_cap_is_derived_from_the_result_budget(self):
        # A guide no single read can carry would be reported valid and then arrive
        # truncated, so the cap is the budget minus the framing, not a round number.
        assert GUIDE_MAX_BYTES == GUIDE_RESULT_BUDGET - 1_000
        assert GUIDE_MAX_BYTES < GUIDE_RESULT_BUDGET

    def test_every_bundled_guide_fits_the_cap(self):
        over = {
            path.stem: len(path.read_bytes())
            for path in BUNDLED_GUIDES_DIR.glob("*.md")
            if len(path.read_bytes()) > GUIDE_MAX_BYTES
        }
        assert over == {}


class TestGuideName:
    """REQ-9.2. Every rejection is decided by the string alone."""

    REJECTED = [
        "a.b",
        ".hidden",
        "trailing.",
        "with\x00nul",
        "sub/x",
        "a\\b",
        "/absolute/x",
        "C:name",
        ".",
        "..",
        "",
    ]

    @pytest.mark.parametrize("name", REJECTED)
    def test_rejected(self, name):
        assert is_guide_name(name) is False

    @pytest.mark.parametrize("name", ["storytelling-vocabulary", "verify", "writing_a_guide", "社内標準", "a1"])
    def test_accepted(self, name):
        assert is_guide_name(name) is True

    @pytest.mark.parametrize("name", [None, 3, ["x"]])
    def test_non_string_rejected(self, name):
        assert is_guide_name(name) is False

    def test_dotted_name_separates_guides_from_styles(self):
        # is_style_name deliberately admits acme.v2; a guide name is also a payload key.
        assert is_style_name("acme.v2") is True
        assert is_guide_name("acme.v2") is False

    @pytest.mark.parametrize("name", REJECTED)
    def test_bad_name_rejected_before_any_filesystem_access(self, name, monkeypatch):
        def forbidden(*args, **kwargs):
            raise AssertionError("guide_meta touched the filesystem for an invalid name")

        monkeypatch.setattr(Path, "read_text", forbidden)
        monkeypatch.setattr(Path, "open", forbidden)
        monkeypatch.setattr(Path, "exists", forbidden)
        assert guide_meta(name, guide("description: x\ntags: [composer]")) == {
            "name": name,
            "category": "name",
        }


class TestValidGuide:
    def test_flow_sequence(self):
        meta = guide_meta("storytelling-vocabulary", guide('description: "Why this shape."\ntags: [orchestrator]'))
        assert meta == {
            "name": "storytelling-vocabulary",
            "description": "Why this shape.",
            "tags": ["orchestrator"],
            "body": "Body line.\n",
        }

    def test_block_sequence(self):
        meta = guide_meta("slide-json-spec", guide("description: The spec.\ntags:\n  - composer-pptx\n  - translate"))
        assert meta["tags"] == ["composer-pptx", "translate"]
        assert set(meta) == {"name", "description", "tags", "body"}

    def test_unindented_block_sequence(self):
        meta = guide_meta("grid", guide("description: The grid.\ntags:\n- composer\n- style"))
        assert meta["tags"] == ["composer", "style"]

    def test_always_is_not_a_key_any_more(self):
        """REQ-1.2: the author is told rather than having the line silently ignored."""
        assert "always" not in guide_meta("table", guide("description: Tables.\ntags: [composer]"))
        for value in ("true", "false", "yes"):
            meta = guide_meta("table", guide(f"description: Tables.\ntags: [composer]\nalways: {value}"))
            assert meta["category"] == "unknown-key", value

    def test_body_carries_no_frontmatter(self):
        meta = guide_meta("verify", guide("description: Rules.\ntags: [composer]", body="# Verify\n\nText.\n"))
        assert meta["body"] == "# Verify\n\nText.\n"
        assert "description:" not in meta["body"]

    def test_blank_line_inside_frontmatter_is_allowed(self):
        meta = guide_meta("table", guide("description: Tables.\n\ntags: [composer]"))
        assert meta["tags"] == ["composer"]

    def test_every_tag_in_the_vocabulary_is_accepted(self):
        for tag in TAGS:
            assert guide_meta("x", guide(f"description: d\ntags: [{tag}]"))["tags"] == [tag]

    def test_text_at_the_cap_is_valid(self):
        front = "description: d\ntags: [composer]"
        filler = "x" * (GUIDE_MAX_BYTES - len(guide(front, body="").encode("utf-8")))
        assert "category" not in guide_meta("big", guide(front, body=filler))


class TestInvalidCategories:
    """REQ-2.6, one case per category."""

    def category(self, name: str, text: str) -> str:
        meta = guide_meta(name, text)
        assert "category" in meta, meta
        assert meta["name"] == name
        return meta["category"]

    def test_name(self):
        assert self.category("a.b", guide("description: d\ntags: [composer]")) == "name"

    def test_frontmatter_missing(self):
        assert self.category("x", "# No frontmatter\n") == "frontmatter"

    def test_frontmatter_unterminated(self):
        assert self.category("x", "---\ndescription: d\ntags: [composer]\n") == "frontmatter"

    def test_frontmatter_comment(self):
        assert self.category("x", guide("# a comment\ndescription: d\ntags: [composer]")) == "frontmatter"

    def test_frontmatter_duplicate_key(self):
        assert self.category("x", guide("description: a\ndescription: b\ntags: [composer]")) == "frontmatter"

    def test_frontmatter_nested_mapping(self):
        assert self.category("x", guide("description: d\ntags: [composer]\nmeta:\n  nested: 1")) == "frontmatter"

    def test_frontmatter_multiline_scalar(self):
        assert self.category("x", guide("description: |\n  two\n  lines\ntags: [composer]")) == "frontmatter"

    def test_frontmatter_null_value(self):
        assert self.category("x", guide("description:\ntags: [composer]")) == "frontmatter"

    def test_frontmatter_sequence_without_a_key(self):
        assert self.category("x", guide("- composer\ndescription: d")) == "frontmatter"

    def test_frontmatter_sequence_under_the_wrong_key(self):
        assert self.category("x", guide("description: d\ntags: [composer]\n- extra")) == "frontmatter"

    def test_unknown_key(self):
        assert self.category("x", guide("description: d\ntags: [composer]\ncategory: guide")) == "unknown-key"

    def test_unknown_key_beats_a_later_failure(self):
        # Precedence: unknown-key (3) is reported even though the tag (6) is also bad.
        assert self.category("x", guide("description: d\ntags: [nope]\nname: x")) == "unknown-key"

    def test_description_absent(self):
        assert self.category("x", guide("tags: [composer]")) == "description"

    def test_description_empty(self):
        assert self.category("x", guide('description: ""\ntags: [composer]')) == "description"

    def test_tags_absent(self):
        assert self.category("x", guide("description: d")) == "tags"

    def test_tags_empty_flow(self):
        assert self.category("x", guide("description: d\ntags: []")) == "tags"

    def test_tags_empty_block(self):
        assert self.category("x", guide("description: d\ntags:")) == "tags"

    def test_tags_not_a_sequence(self):
        assert self.category("x", guide("description: d\ntags: composer")) == "tags"

    def test_tags_unterminated_flow(self):
        assert self.category("x", guide("description: d\ntags: [composer")) == "tags"

    def test_tag_value_outside_the_vocabulary(self):
        assert self.category("x", guide("description: d\ntags: [review]")) == "tag-value"

    def test_unknown_key_beats_tag_value(self):
        # Precedence: unknown-key (3) before tag-value (6).
        assert self.category("x", guide("description: d\ntags: [review]\nalways: yes")) == "unknown-key"

    def test_tag_value_empty_item(self):
        assert self.category("x", guide("description: d\ntags: [composer, ]")) == "tag-value"

    def test_always_is_an_unknown_key(self):
        assert self.category("x", guide("description: d\ntags: [composer]\nalways: yes")) == "unknown-key"
        assert self.category("x", guide("description: d\ntags: [composer]\nalways: true")) == "unknown-key"

    def test_size_over_the_cap(self):
        text = guide("description: d\ntags: [composer]", body="x" * (GUIDE_MAX_BYTES + 1))
        assert self.category("big", text) == "size"

    def test_size_is_measured_in_bytes_not_characters(self):
        # Multi-byte text over the cap in bytes while under it in characters.
        body = "あ" * (GUIDE_MAX_BYTES // 3)
        text = guide("description: d\ntags: [composer]", body=body)
        assert len(text) < GUIDE_MAX_BYTES < len(text.encode("utf-8"))
        assert self.category("big", text) == "size"

    def test_size_is_reported_last(self):
        # Precedence: a bad tag (6) is reported even on an oversize guide (8).
        text = guide("description: d\ntags: [review]", body="x" * (GUIDE_MAX_BYTES + 1))
        assert self.category("big", text) == "tag-value"


class TestSizeOfWhatRidesInEveryListing:
    """A description rides in every listing, and a listing rides in every start_* return."""

    def test_a_description_at_the_cap_is_valid(self):
        from sdpm.knowledge.reference import GUIDE_DESCRIPTION_MAX

        front = f"description: {'d' * GUIDE_DESCRIPTION_MAX}\ntags: [composer]"
        assert "category" not in guide_meta("x", guide(front))

    def test_a_longer_description_is_invalid(self):
        from sdpm.knowledge.reference import GUIDE_DESCRIPTION_MAX

        front = f"description: {'d' * (GUIDE_DESCRIPTION_MAX + 1)}\ntags: [composer]"
        assert guide_meta("x", guide(front))["category"] == "description"

    def test_the_cap_is_above_every_bundled_description(self):
        from pathlib import Path

        from sdpm.knowledge.reference import GUIDE_DESCRIPTION_MAX

        longest = max(
            len(guide_meta(p.stem, p.read_text(encoding="utf-8"))["description"])
            for p in Path("sdpm/references/guides").glob("*.md")
        )
        assert longest <= GUIDE_DESCRIPTION_MAX

    @pytest.mark.parametrize("name", ["a\tb", "a\nb", " a", "a ", "x" * 101, "C:name"])
    def test_a_name_that_is_not_one_clean_component_is_rejected(self, name):
        assert is_guide_name(name) is False

    def test_an_interior_space_is_still_a_name(self):
        # No stricter than REQ-2.5 states: a style name admits one, and so does a path.
        assert is_guide_name("house rules") is True


class TestTheWebUiMirrorsTheReservedList:
    """The local Web UI refuses these names too, from its own copy of the list.

    It cannot import Python, and the file already mirrors ``is_guide_name`` the same way and
    says so. Two lists that must agree and nothing comparing them is how they come apart, and
    the cost here is a write that reports success and leaves a file nothing ever reads.
    """

    TS = Path(__file__).parents[1] / "web-ui" / "src" / "lib" / "local" / "guideName.ts"

    def test_the_two_lists_are_the_same(self) -> None:
        from sdpm.knowledge.reference import RESERVED_GUIDES

        block = self.TS.read_text(encoding="utf-8").split("export const RESERVED_GUIDES = [")[1].split("]")[0]
        assert tuple(re.findall(r'"([^"]+)"', block)) == RESERVED_GUIDES

    def test_both_write_routes_consult_it(self) -> None:
        routes = Path(__file__).parents[1] / "web-ui" / "src" / "app" / "api" / "guides" / "user"
        for route in (routes / "route.ts", routes / "[name]" / "route.ts"):
            assert "isReservedGuideName" in route.read_text(encoding="utf-8"), route.name


class TestTheWebUiMirrorsTheGrammar:
    """The local Web UI's save route refuses a guide the engine would refuse, naming the
    same category.

    Before this, the route checked only that the text started with ``---``, so a guide with
    ``tags: [review]`` — a tag no role reads — was written and answered 200. The author heard
    nothing; the guide appeared in no hand-over, and the only report of why was in a listing
    they had no reason to open. The route cannot import Python, so it carries a mirror of the
    grammar, and these tests are what keeps the two from drifting: both are run over one
    table of cases, and the vocabulary and caps it refuses against are compared value by
    value.
    """

    WEB_UI = Path(__file__).parents[1] / "web-ui"
    LIB = WEB_UI / "src" / "lib" / "local" / "guideMeta.ts"
    CASES = WEB_UI / "src" / "test" / "fixtures" / "guideFrontmatter.json"

    @staticmethod
    def _expand(text: str) -> str:
        """``{c*N}`` -> the character c, N times. The fixture's own convention."""
        return re.sub(r"\{(.)\*(\d+)\}", lambda m: m.group(1) * int(m.group(2)), text)

    @pytest.fixture
    def cases(self) -> list[dict]:
        import json

        rows = json.loads(self.CASES.read_text(encoding="utf-8"))["cases"]
        assert len(rows) >= 41, "the shared table lost cases"
        return rows

    def test_the_engine_agrees_with_every_case(self, cases) -> None:
        # The same table web-ui/src/lib/local/guideMeta.test.ts runs guideProblem over. A
        # disagreement means one of the two surfaces is lying to an author.
        verdicts = {}
        for row in cases:
            meta = guide_meta("x", self._expand(row["text"]))
            verdicts[row["label"]] = meta.get("category")
        assert verdicts == {row["label"]: row["category"] for row in cases}

    def test_the_table_covers_every_category_the_engine_can_report(self, cases) -> None:
        # `name` is not here: the route checks the name separately, before the text.
        covered = {row["category"] for row in cases}
        assert covered == {None, "frontmatter", "unknown-key", "description", "tags",
                           "tag-value", "size"}

    def test_the_vocabulary_and_the_caps_are_the_same_values(self) -> None:
        from sdpm.knowledge.reference import GUIDE_DESCRIPTION_MAX

        text = self.LIB.read_text(encoding="utf-8")
        tags = text.split("export const GUIDE_TAGS = [")[1].split("]")[0]
        assert tuple(re.findall(r'"([^"]+)"', tags)) == TAGS

        def number(name: str) -> int:
            line = text.split(f"export const {name} = ")[1].split("\n")[0]
            return int(line.rstrip().rstrip(",").replace("_", ""))

        assert number("GUIDE_DESCRIPTION_MAX") == GUIDE_DESCRIPTION_MAX
        assert number("GUIDE_MAX_BYTES") == GUIDE_MAX_BYTES

    def test_the_keys_are_the_same_two(self) -> None:
        from sdpm.knowledge.reference import _GUIDE_KEYS

        block = self.LIB.read_text(encoding="utf-8").split("const GUIDE_KEYS = [")[1].split("]")[0]
        assert tuple(re.findall(r'"([^"]+)"', block)) == _GUIDE_KEYS

    def test_the_save_route_consults_it(self) -> None:
        route = self.WEB_UI / "src" / "app" / "api" / "guides" / "user" / "route.ts"
        text = route.read_text(encoding="utf-8")
        assert "guideProblem(text)" in text
        # The check the route used to carry on its own, which passed `tags: [review]`.
        assert 'text.startsWith("---")' not in text
