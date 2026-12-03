# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""The two guide tools, and the one collection behind both of them.

Before this, a guide was reachable only by being named — by code, by a role document or
by another guide — and the only enumeration anywhere was a FileNotFoundError message.
list_guides answers "which guides exist"; read_guides turns a name from it into text.
Both resolve through the merged collection, so a user's guide shadows a bundled one for
listing and reading alike, on the local surface and on the remote.
"""

import json
from pathlib import Path

import pytest

from sdpm import tools as contract
from sdpm.knowledge.reference import (
    TAGS,
    build_collection,
    guides_by_name,
    guides_listing,
    join_guides,
)

GUIDE = "---\ndescription: {desc}\ntags: [{tags}]\n---\n\n{body}\n"


@pytest.fixture
def user_dir(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    directory = tmp_path / "guides"
    directory.mkdir()
    monkeypatch.setenv("SDPM_GUIDES_DIR", str(directory))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setenv("APPDATA", str(tmp_path / "config"))
    from sdpm import entry

    monkeypatch.setattr(entry, "_guide_cache", None)
    return directory


def entry_for(name: str, tags: str = "orchestrator", body: str = "Body.", desc: str = "") -> dict[str, str]:
    text = GUIDE.format(desc=desc or f"{name} does a thing.", tags=tags, body=body)
    return {"name": name, "location": f"/store/{name}.md", "text": text}


def listed(payload: dict) -> list[dict]:
    """Every guide a listing shows, the user's block before the bundled one (REQ-3.1)."""
    return payload["user_guides"] + payload["bundled_guides"]


class TestListGuidesTool:
    def test_without_a_role_it_lists_everything(self) -> None:
        result = contract.list_guides()
        assert result["role"] == ""
        assert len(listed(result)) == 38
        assert "invalid" not in result

    def test_each_entry_carries_the_listing_fields(self) -> None:
        # No source field: the block an entry is in says it (REQ-3.2).
        shown = listed(contract.list_guides())[0]
        assert set(shown) == {"name", "description", "tags"}

    @pytest.mark.parametrize("role", TAGS)
    def test_a_role_narrows_the_list(self, role: str) -> None:
        result = contract.list_guides(role)
        assert result["role"] == role
        assert listed(result)
        assert all(role in g["tags"] for g in listed(result))

    def test_the_composer_modes_see_different_specs(self) -> None:
        pptx = {g["name"] for g in listed(contract.list_guides("composer-pptx"))}
        html = {g["name"] for g in listed(contract.list_guides("composer-html"))}
        assert "slide-json-spec" in pptx and "slide-json-spec" not in html
        assert "slide-html-spec" in html and "slide-html-spec" not in pptx

    def test_management_holds_the_guides_about_sdpm_itself(self) -> None:
        names = {g["name"] for g in listed(contract.list_guides("management"))}
        assert names == {"hand-edit-sync", "import-animations", "import-pptx", "writing-a-guide"}

    def test_an_unknown_role_is_an_error_naming_the_valid_values(self) -> None:
        result = contract.list_guides("reviewer")
        assert "guides" not in result
        for tag in TAGS:
            assert tag in result["error"]
        assert "reviewer" in result["error"]

    def test_its_description_says_what_it_answers(self) -> None:
        doc = contract.list_guides.__doc__
        assert "Which guides exist" in doc
        assert "read_guides" in doc

    def test_list_styles_is_untouched(self) -> None:
        assert "styles" in contract.list_styles()


class TestReadGuidesTool:
    def test_one_name_comes_back_under_its_heading(self) -> None:
        result = contract.read_guides(["grid"])
        assert set(result) == {"guides_text"}
        assert result["guides_text"].startswith("# Guide: grid\n\n")

    def test_several_names_come_back_in_ascending_order(self) -> None:
        result = contract.read_guides(["writing-ja", "aws-design", "html-deck"])
        assert set(result) == {"guides_text"}  # all three fit, so nothing is reported
        assert [line for line in result["guides_text"].splitlines() if line.startswith("# Guide: ")] == [
            "# Guide: aws-design",
            "# Guide: html-deck",
            "# Guide: writing-ja",
        ]

    def test_two_calls_are_byte_identical(self) -> None:
        first = contract.read_guides(["grid", "table"])["guides_text"]
        second = contract.read_guides(["grid", "table"])["guides_text"]
        assert first.encode("utf-8") == second.encode("utf-8")

    def test_no_frontmatter_survives(self) -> None:
        text = contract.read_guides(["grid"])["guides_text"]
        assert "tags:" not in text and "description:" not in text

    def test_an_unknown_name_names_what_does_exist(self) -> None:
        """Reported per name rather than raised, so one typo keeps the rest of the call.

        The reader still raises; the tool resolves the names against the collection first
        and reports the ones nobody can resolve, carrying the same list of what does exist
        that the exception carried.
        """
        result = contract.read_guides(["grid", "no-such-guide"])
        assert "# Guide: grid" in result["guides_text"]
        error = result["errors"]["no-such-guide"]
        assert "no-such-guide" in error
        assert "grid" in error

    def test_it_takes_names_and_nothing_else(self) -> None:
        # No role or mode selector: the only way to address a guide is by name.
        import inspect

        assert list(inspect.signature(contract.read_guides).parameters) == ["names"]

    def test_the_budget_holds_for_every_declared_mandatory_set(self) -> None:
        """REQ-2.2's sets, read off the workflow documents rather than copied here."""
        from sdpm.knowledge.reference import GUIDE_RESULT_BUDGET
        from test_bundled_guides_contract import MANDATORY, WORKFLOWS_DIR, _declared

        declared = {role: _declared(WORKFLOWS_DIR / f"{role}.md") for role in MANDATORY}
        assert declared == MANDATORY  # the documents are the source; this is the pin
        for role, names in declared.items():
            if names is None:
                continue  # style has no mandatory guide
            size = len(json.dumps(contract.read_guides(sorted(names)), ensure_ascii=False))
            assert size <= GUIDE_RESULT_BUDGET, (role, size)


class TestReadGuidesStaysInsideTheBudget:
    """A result past the budget is filed away by the client and the model sees its ends.

    So the read fills to the budget and says what it left, instead of handing over a set
    nobody can read. Both halves matter: the result fits, and the caller is told.
    """

    def test_a_set_over_the_budget_comes_back_inside_it(self) -> None:
        from sdpm.knowledge.reference import GUIDE_RESULT_BUDGET

        result = contract.read_guides(["grid", "table", "verify"])
        assert len(json.dumps(result, ensure_ascii=False)) <= GUIDE_RESULT_BUDGET

    def test_what_did_not_fit_comes_back_by_name_with_what_to_do(self) -> None:
        result = contract.read_guides(["grid", "table", "verify"])
        # grid (14,529) fits; table and verify do not, in name order after it.
        assert result["not_included"] == ["table", "verify"]
        assert "read_guides again" in result["note"]

    def test_the_text_carries_the_note_too_for_a_caller_that_keeps_only_the_text(self) -> None:
        # agent/modes picks guides_text and drops every sibling key, so a note living
        # only in a key reaches that model as nothing at all.
        text = contract.read_guides(["grid", "table", "verify"])["guides_text"]
        assert "# Not included" in text
        assert "table" in text.split("# Not included")[1]
        assert "read_guides again" in text

    def test_the_note_names_the_budget_as_the_docs_write_it(self) -> None:
        from sdpm.knowledge.reference import GUIDE_RESULT_BUDGET

        result = contract.read_guides(["grid", "table", "verify"])
        assert f"{GUIDE_RESULT_BUDGET:,}-character budget" in result["note"]

    def test_same_source_guides_shed_by_name_not_by_the_order_asked_for(self) -> None:
        """REQ-6.1's second component. Supplied in reverse name order, so a fill that kept the
        caller's order would keep `table` and shed `grid` instead."""
        result = contract.read_guides(["table", "grid"])
        assert "# Guide: grid" in result["guides_text"]
        assert "# Guide: table" not in result["guides_text"]
        assert result["not_included"] == ["table"]

    def test_the_users_own_guide_sheds_before_a_bundled_one(self, user_dir: Path) -> None:
        """REQ-6.1: bundled first, so a preference is what goes — whatever the names sort to."""
        (user_dir / "aaa-mine.md").write_text(
            GUIDE.format(desc="Mine.", tags="composer", body="x" * 23_000), encoding="utf-8",
        )
        # By name alone the user's guide would come first; by source it goes last and sheds.
        result = contract.read_guides(["aaa-mine", "verify"])
        assert result["not_included"] == ["aaa-mine"]
        assert "# Guide: verify" in result["guides_text"]

    def test_a_set_that_fits_reports_nothing(self) -> None:
        result = contract.read_guides(["aws-design", "html-deck"])
        assert set(result) == {"guides_text"}

    def test_the_fill_is_stable_across_calls(self) -> None:
        first = contract.read_guides(["grid", "table", "verify"])
        second = contract.read_guides(["grid", "table", "verify"])
        assert first == second


class TestShadowing:
    """REQ-9.12: one winning entry, whichever surface asks."""

    def test_a_user_guide_is_listed_and_read_as_its_own(self, user_dir: Path) -> None:
        (user_dir / "grid.md").write_text(
            GUIDE.format(desc="My grid rules.", tags="composer, style", body="Mine."), encoding="utf-8"
        )
        result = contract.list_guides("composer")
        # The block it is in says it is the user's; the entry itself no longer carries source.
        assert [g["name"] for g in result["user_guides"]] == ["grid"]
        assert "grid" not in {g["name"] for g in result["bundled_guides"]}
        assert next(g for g in result["user_guides"])["description"] == "My grid rules."
        assert contract.read_guides(["grid"])["guides_text"] == "# Guide: grid\n\nMine.\n"

    def test_a_user_guide_reaches_the_roles_it_is_tagged_for(self, user_dir: Path) -> None:
        (user_dir / "house-rules.md").write_text(
            "---\ndescription: Our rules — read before writing any slide.\ntags: [composer]\n---\n\nAlways this.\n",
            encoding="utf-8",
        )
        from sdpm.entry import _ROLE_TAGS, guide_collection
        from sdpm.knowledge.reference import select_guides

        for role in ("composer-pptx", "composer-html"):
            shown = {g["name"] for g in listed(select_guides(guide_collection(), _ROLE_TAGS[role]))}
            assert "house-rules" in shown, role
        assert "house-rules" not in {
            g["name"] for g in listed(select_guides(guide_collection(), _ROLE_TAGS["style"]))
        }

    def test_an_invalid_user_guide_is_reported_in_the_listing(self, user_dir: Path) -> None:
        (user_dir / "broken.md").write_text("---\ndescription: d\ntags: [review]\n---\n\nx\n", encoding="utf-8")
        result = contract.list_guides()
        assert result["invalid"] == [
            {"path": str(user_dir / "broken.md"), "category": "tag-value"}
        ]
        assert "broken" not in {g["name"] for g in listed(result)}


class TestEngineFunctionsServeBothSurfaces:
    """The remote passes an S3-built collection to the same two functions."""

    def test_listing_an_s3_built_collection(self) -> None:
        collection = build_collection([
            ("user", [entry_for("mine", desc="Mine.")]),
            ("builtin", [entry_for("theirs")]),
        ])
        result = guides_listing(collection, "orchestrator")
        assert [g["name"] for g in result["user_guides"]] == ["mine"]
        assert [g["name"] for g in result["bundled_guides"]] == ["theirs"]

    def test_reading_an_s3_built_collection(self) -> None:
        collection = build_collection([("user", [entry_for("mine", body="From S3.")])])
        assert join_guides(guides_by_name(collection, ["mine"])) == "# Guide: mine\n\nFrom S3.\n"

    def test_the_user_entry_wins_for_reading_too(self) -> None:
        collection = build_collection([
            ("user", [entry_for("grid", body="Mine.")]),
            ("builtin", [entry_for("grid", body="Theirs.")]),
        ])
        assert guides_by_name(collection, ["grid"]) == {"grid": "Mine.\n"}

    def test_an_unknown_role_errors_before_anything_is_listed(self) -> None:
        collection = build_collection([("builtin", [entry_for("x")])])
        assert "error" in guides_listing(collection, "nope")


class TestTheTwoBlocks:
    """REQ-3.1-3.3: the user's guides are their own block, first, each block by name."""

    def test_the_users_block_comes_first_in_the_payload(self) -> None:
        # A model reads the keys in order, so the block it would otherwise miss leads.
        assert list(contract.list_guides())[:2] == ["user_guides", "bundled_guides"]

    def test_each_block_is_ascending_by_name_from_unsorted_input(self) -> None:
        collection = build_collection([
            ("user", [entry_for("zulu"), entry_for("alpha")]),
            ("builtin", [entry_for("yankee"), entry_for("bravo")]),
        ])
        result = guides_listing(collection, "orchestrator")
        assert [g["name"] for g in result["user_guides"]] == ["alpha", "zulu"]
        assert [g["name"] for g in result["bundled_guides"]] == ["bravo", "yankee"]

    def test_a_shadowing_guide_appears_once_and_in_the_users_block(self) -> None:
        collection = build_collection([
            ("user", [entry_for("grid", desc="Mine.")]),
            ("builtin", [entry_for("grid", desc="Theirs.")]),
        ])
        result = guides_listing(collection, "orchestrator")
        assert [g["name"] for g in result["user_guides"]] == ["grid"]
        assert result["bundled_guides"] == []

    def test_no_entry_carries_a_source_field(self) -> None:
        result = contract.list_guides()
        assert all("source" not in g for g in listed(result))


class TestTheCliMirrorsTheTool:
    """``pptx_builder.py list_guides`` reads the same collection the MCP tools do.

    Nothing covered this function before, so a change to the listing's fields or keys broke
    the CLI with every other check still green (REQ-3.7).
    """

    @staticmethod
    def _run(role: str = "") -> str:
        import importlib.util
        from argparse import Namespace

        path = Path(__file__).resolve().parents[1] / "sdpm" / "scripts" / "pptx_builder.py"
        spec = importlib.util.spec_from_file_location("pptx_builder_cli", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        import io
        from contextlib import redirect_stdout

        buffer = io.StringIO()
        with redirect_stdout(buffer):
            module.cmd_list_guides(Namespace(role=role))
        return buffer.getvalue()

    def test_it_prints_every_guide_the_role_can_see(self) -> None:
        out = self._run("composer")
        shown = {g["name"] for g in listed(contract.list_guides("composer"))}
        for name in shown:
            assert name in out, name

    def test_it_marks_nothing(self) -> None:
        # The former `*` meant "this role must read it", which the frontmatter no longer says.
        body = [ln for ln in self._run("composer").splitlines() if ln and not ln.startswith("#")]
        assert body and not any(ln.startswith("*") for ln in body), body[:3]

    def test_it_prints_the_two_headings_whole_and_in_order(self) -> None:
        # Whole lines, not substrings: REQ-3.7 defines the complete form, and a substring
        # check would accept a decorated heading that no longer matches it.
        headings = [ln for ln in self._run("composer").splitlines() if ln.startswith("#")]
        assert headings == ["# Your guides (composer)", "# Bundled guides"]

    def test_without_a_role_the_first_heading_carries_no_role(self) -> None:
        headings = [ln for ln in self._run().splitlines() if ln.startswith("#")]
        assert headings == ["# Your guides", "# Bundled guides"]
