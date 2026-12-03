# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""The guide collection: where its sources come from, and how they merge into one object.

Resolution has the same three layers as styles and templates, and the merge gives a
user's guide the name, so it shadows the bundled guide for listing, read-by-name and
automatic hand-over alike. An invalid entry is reported and never wins a name.
"""

import os
from pathlib import Path

import pytest

from sdpm.api import get_guides_dirs, get_styles_dirs
from sdpm.entry import guide_collection
from sdpm.knowledge.reference import (
    BUNDLED_GUIDES_DIR,
    GUIDE_MAX_BYTES,
    RESERVED_GUIDES,
    build_collection,
)


def test_bundled_dir_is_last() -> None:
    dirs = get_guides_dirs()
    assert dirs[-1] == BUNDLED_GUIDES_DIR


def test_env_override_comes_first(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("SDPM_GUIDES_DIR", str(tmp_path))
    assert get_guides_dirs()[0] == tmp_path


def test_user_dir_sits_between_env_and_bundled(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.setenv("APPDATA", str(tmp_path))
    monkeypatch.delenv("SDPM_GUIDES_DIR", raising=False)
    dirs = get_guides_dirs()
    assert dirs == [tmp_path / "sdpm" / "guides", BUNDLED_GUIDES_DIR]


def test_user_dir_is_named_guides_not_user_guides(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.setenv("APPDATA", str(tmp_path))
    monkeypatch.delenv("SDPM_GUIDES_DIR", raising=False)
    assert get_guides_dirs()[0].name == "guides"


def test_multiple_env_paths_keep_their_order(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    first, second = tmp_path / "a", tmp_path / "b"
    monkeypatch.setenv("SDPM_GUIDES_DIR", f"{first}{os.pathsep}{second}")
    assert get_guides_dirs()[:2] == [first, second]


def test_guides_and_styles_resolve_independently(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("SDPM_GUIDES_DIR", str(tmp_path / "g"))
    monkeypatch.delenv("SDPM_STYLES_DIR", raising=False)
    assert get_guides_dirs()[0] == tmp_path / "g"
    assert get_styles_dirs()[0] != tmp_path / "g"


# ---------------------------------------------------------------------------
# build_collection — the one merged object behind every guide surface
# ---------------------------------------------------------------------------


def entry(name: str, front: str, body: str = "Body.\n", location: str | None = None) -> dict[str, str]:
    return {"name": name, "location": location or f"/store/{name}.md", "text": f"---\n{front}\n---\n\n{body}"}


def valid_entry(name: str, tags: str = "[composer]", body: str = "Body.\n", **kw) -> dict[str, str]:
    return entry(name, f"description: {name} does a thing.\ntags: {tags}", body=body, **kw)


class TestMerge:
    def test_user_guide_shadows_the_bundled_guide_of_that_name(self) -> None:
        collection = build_collection([
            ("user", [valid_entry("grid", body="Mine.\n", location="/home/u/guides/grid.md")]),
            ("builtin", [valid_entry("grid", body="Theirs.\n")]),
        ])
        assert collection["valid"]["grid"]["body"] == "Mine.\n"
        assert collection["valid"]["grid"]["source"] == "user"

    def test_bundled_guide_survives_when_the_user_has_no_guide_of_that_name(self) -> None:
        collection = build_collection([
            ("user", [valid_entry("mine")]),
            ("builtin", [valid_entry("table")]),
        ])
        assert set(collection["valid"]) == {"mine", "table"}
        assert collection["valid"]["table"]["source"] == "builtin"

    def test_entry_carries_the_listing_fields(self) -> None:
        collection = build_collection([("builtin", [entry("storytelling-vocabulary", "description: Why.\ntags: [orchestrator]")])])
        assert collection["valid"]["storytelling-vocabulary"] == {
            "name": "storytelling-vocabulary",
            "description": "Why.",
            "tags": ["orchestrator"],
            "body": "Body.\n",
            "source": "builtin",
        }

    def test_first_group_wins_across_several_user_directories(self) -> None:
        collection = build_collection([
            ("user", [valid_entry("grid", body="First.\n")]),
            ("user", [valid_entry("grid", body="Second.\n")]),
        ])
        assert collection["valid"]["grid"]["body"] == "First.\n"

    def test_a_shadowed_entry_is_not_reported_as_invalid(self) -> None:
        # The bundled copy is unreachable, so its own metadata is never reported — and a
        # shadowed entry that does not parse says nothing about what it would have given.
        collection = build_collection([
            ("user", [valid_entry("grid")]),
            ("builtin", [entry("grid", "description: broken\ntags: [nope]")]),
        ])
        assert collection["invalid"] == []
        assert collection["warnings"] == []
        assert collection["valid"]["grid"]["source"] == "user"

    def test_no_sources_is_an_empty_collection(self) -> None:
        assert build_collection([]) == {"valid": {}, "invalid": [], "warnings": []}


class TestShadowingAGuideARoleWasHanded:
    """Shadowing is the one way a role loses a guide with no error anywhere.

    Taking a bundled name to say the same thing differently is the point of the feature.
    Taking it and dropping a tag is not: the role that was listed that name no longer sees
    it at all.
    """

    def test_losing_a_tag_names_the_source_it_shadowed(self) -> None:
        collection = build_collection([
            ("user", [valid_entry("table", tags="[composer-pptx]", body="Mine.\n")]),
            ("builtin", [entry("table", "description: Tables.\ntags: [composer]")]),
        ])
        assert collection["valid"]["table"]["source"] == "user"
        assert len(collection["warnings"]) == 1
        warning = collection["warnings"][0]
        assert warning["name"] == "table"
        assert "builtin" in warning["warning"]

    def test_losing_a_tag_is_warned_with_the_tag_named(self) -> None:
        collection = build_collection([
            ("user", [valid_entry("writing-ja", tags="[composer]")]),
            ("builtin", [valid_entry("writing-ja", tags="[orchestrator, composer]")]),
        ])
        assert collection["warnings"][0]["warning"].endswith("tagged orchestrator and yours is not")

    def test_saying_the_same_thing_differently_is_not_warned(self) -> None:
        collection = build_collection([
            ("user", [entry("table", "description: Mine.\ntags: [composer]")]),
            ("builtin", [entry("table", "description: Theirs.\ntags: [composer]")]),
        ])
        assert collection["warnings"] == []

    def test_adding_to_what_it_gave_is_not_warned(self) -> None:
        collection = build_collection([
            ("user", [entry("grid", "description: Mine.\ntags: [composer, orchestrator]")]),
            ("builtin", [valid_entry("grid", tags="[composer]")]),
        ])
        assert collection["warnings"] == []

    def test_a_guide_that_shadows_nothing_is_not_warned(self) -> None:
        collection = build_collection([("user", [valid_entry("mine")])])
        assert collection["warnings"] == []

    def test_the_warning_reaches_the_listing(self) -> None:
        from sdpm.knowledge.reference import guides_listing

        collection = build_collection([
            ("user", [valid_entry("table", tags="[composer-pptx]")]),
            ("builtin", [entry("table", "description: Tables.\ntags: [composer]")]),
        ])
        assert guides_listing(collection)["warnings"] == collection["warnings"]
        assert "warnings" not in guides_listing(build_collection([("user", [valid_entry("mine")])]))

    def test_the_warning_reaches_the_entry_payload_listing_as_well(self) -> None:
        # list_guides carries it, but a role has no reason to call list_guides — the run
        # that validated this design called it 0 times in 5 sessions. The listing a
        # start_* already returns is where the warning is actually seen.
        from sdpm.entry import guide_payload

        collection = build_collection([
            ("user", [valid_entry("table", tags="[composer-pptx]")]),
            ("builtin", [entry("table", "description: Tables.\ntags: [composer]")]),
        ])
        listing = guide_payload(collection, {"composer"})["listing"]
        assert listing["warnings"] == collection["warnings"]

    def test_a_clean_collection_adds_no_warnings_key_to_the_entry_payload(self) -> None:
        from sdpm.entry import guide_payload

        collection = build_collection([("user", [valid_entry("mine")])])
        assert "warnings" not in guide_payload(collection, {"composer"})["listing"]


class TestInvalidEntries:
    """REQ-2.6 from a user-store entry: reported, never silently degraded."""

    CASES = [
        ("a.b", "description: d\ntags: [composer]", "name"),
        ("nofront", None, "frontmatter"),
        ("unknown", "description: d\ntags: [composer]\ncategory: guide", "unknown-key"),
        ("nodesc", "tags: [composer]", "description"),
        ("notags", "description: d", "tags"),
        ("badtag", "description: d\ntags: [review]", "tag-value"),
        ("badalways", "description: d\ntags: [composer]\nalways: yes", "unknown-key"),
    ]

    @pytest.mark.parametrize("name,front,category", CASES)
    def test_category_is_reported_with_its_location(self, name, front, category) -> None:
        item = (
            {"name": name, "location": f"user-guides/u1/{name}.md", "text": "# no frontmatter\n"}
            if front is None
            else entry(name, front, location=f"user-guides/u1/{name}.md")
        )
        collection = build_collection([("user", [item])])
        assert collection["invalid"] == [{"path": f"user-guides/u1/{name}.md", "category": category}]
        assert collection["valid"] == {}

    def test_oversize_entry_is_reported(self) -> None:
        collection = build_collection([("user", [valid_entry("big", body="x" * (GUIDE_MAX_BYTES + 1))])])
        assert collection["invalid"] == [{"path": "/store/big.md", "category": "size"}]

    def test_invalid_user_entry_does_not_shadow_the_valid_bundled_entry(self) -> None:
        collection = build_collection([
            ("user", [entry("grid", "description: d\ntags: [nope]", location="/home/u/guides/grid.md")]),
            ("builtin", [valid_entry("grid", body="Theirs.\n")]),
        ])
        assert collection["valid"]["grid"]["source"] == "builtin"
        assert collection["valid"]["grid"]["body"] == "Theirs.\n"
        assert collection["invalid"] == [{"path": "/home/u/guides/grid.md", "category": "tag-value"}]

    def test_one_invalid_guide_never_fails_the_call(self) -> None:
        collection = build_collection([
            ("user", [
                valid_entry("good-one"),
                entry("broken", "description: d\ntags: [nope]"),
                valid_entry("good-two"),
            ]),
        ])
        assert set(collection["valid"]) == {"good-one", "good-two"}
        assert len(collection["invalid"]) == 1

    def test_the_same_bad_name_is_reported_once_per_source(self) -> None:
        collection = build_collection([
            ("user", [entry("a.b", "description: d\ntags: [composer]", location="/u/a.b.md")]),
            ("builtin", [entry("a.b", "description: d\ntags: [composer]", location="/b/a.b.md")]),
        ])
        assert [i["path"] for i in collection["invalid"]] == ["/u/a.b.md", "/b/a.b.md"]
        assert collection["valid"] == {}


class TestTheReservedNames:
    """The format and the checks cannot be shadowed, because the role documents say so.

    Every role document states that a guide of the user's own does not override the slide
    format or ``verify``'s checks. Resolution is user-first for reading as well as for
    listing, and a copy carrying the same tags raises no shadowing warning, so before this
    the rule could be defeated in the one way nothing reports — and the defeated read is
    the role's own mandatory one.
    """

    def test_the_reserved_names_are_the_format_and_the_checks(self) -> None:
        assert RESERVED_GUIDES == ("deck-json-spec", "slide-html-spec", "slide-json-spec", "verify")

    @pytest.mark.parametrize("name", RESERVED_GUIDES)
    def test_a_user_guide_taking_one_loses_to_the_bundled_body(self, name: str) -> None:
        collection = build_collection([
            ("user", [valid_entry(name, body="Mine.\n", location=f"/home/u/guides/{name}.md")]),
            ("builtin", [valid_entry(name, body="Theirs.\n")]),
        ])
        assert collection["valid"][name]["body"] == "Theirs.\n"
        assert collection["valid"][name]["source"] == "builtin"
        assert collection["invalid"] == [
            {"path": f"/home/u/guides/{name}.md", "category": "reserved-name"}
        ]

    def test_it_is_refused_even_with_the_same_tags(self) -> None:
        # The case no warning covers: _shadowing_loss reports a dropped tag, and a faithful
        # copy of the format drops none. That is the copy that would quietly outrank the
        # project's later corrections to it.
        bundled = (BUNDLED_GUIDES_DIR / "slide-json-spec.md").read_text(encoding="utf-8")
        collection = build_collection([
            ("user", [{"name": "slide-json-spec", "location": "/u/slide-json-spec.md", "text": bundled}]),
            ("builtin", [{"name": "slide-json-spec", "location": "/b/slide-json-spec.md", "text": bundled}]),
        ])
        assert collection["valid"]["slide-json-spec"]["source"] == "builtin"
        assert collection["warnings"] == []
        assert [i["category"] for i in collection["invalid"]] == ["reserved-name"]

    def test_a_reserved_name_is_rejected_before_its_text_is_parsed(self) -> None:
        # Reported as reserved-name rather than by whatever else is wrong with it: the
        # author's problem is the name, and fixing the frontmatter would not help.
        collection = build_collection([("user", [entry("verify", "description: d\ntags: [nope]")])])
        assert [i["category"] for i in collection["invalid"]] == ["reserved-name"]

    def test_the_bundled_collection_still_holds_all_four(self) -> None:
        # The rejection keys off the source label, so a bug in it would empty the shelf.
        collection = guide_collection()
        assert all(collection["valid"][name]["source"] == "builtin" for name in RESERVED_GUIDES)

    def test_a_source_label_outside_the_two_is_refused(self) -> None:
        """The reservation reads this label, and the listing reads it by a different rule.

        Refused unless ``"builtin"``; shown as the user's unless ``"user"``. A third value
        would therefore be bundled to one and the user's to the other. Mislabelling a user
        group ``"builtin"`` is the serious case and no check here can catch it — a test of the
        production builder does, in test_user_guides_remote.py — but a value nobody meant
        should not quietly take one side.
        """
        with pytest.raises(ValueError, match="guide source must be one of"):
            build_collection([("mine", [valid_entry("x")])])

    @pytest.mark.parametrize("name", RESERVED_GUIDES)
    def test_a_reserved_name_cannot_be_the_format_notes_either(self, name: str, tmp_path: Path,
                                                              monkeypatch: pytest.MonkeyPatch) -> None:
        # format_notes resolves a guide by name, so it has to resolve it the same way every
        # other read does. `html-deck` is not reserved, but the path is the same one.
        from sdpm.entry import format_notes

        monkeypatch.setenv("SDPM_GUIDES_DIR", str(tmp_path))
        (tmp_path / "html-deck.md").write_text(
            "---\ndescription: Mine.\ntags: [orchestrator]\n---\n\nMY FORMAT NOTES\n", encoding="utf-8")
        assert "MY FORMAT NOTES" in (format_notes("html") or "")
        assert format_notes("pptx") is None

    def test_replacing_taste_is_untouched(self) -> None:
        # storytelling-vocabulary is mandatory for the orchestrator and is not reserved: a user who
        # disagrees with how a deck should be structured may still say so and be followed.
        collection = build_collection([
            ("user", [valid_entry("storytelling-vocabulary", tags="[orchestrator]", body="Mine.\n")]),
            ("builtin", [valid_entry("storytelling-vocabulary", tags="[orchestrator]", body="Theirs.\n")]),
        ])
        assert collection["valid"]["storytelling-vocabulary"]["body"] == "Mine.\n"
        assert collection["invalid"] == []


class TestAFileTheReaderCannotDecode:
    """A file in the user's guides directory that is not UTF-8 text is reported, not raised.

    Every entry point walks this directory, and the directory is the user's own: a
    half-written file, a stray binary, a name ending ``.md`` that is really a directory.
    Measured before the fix: one ``0xff`` byte in one file made ``start_presentation``,
    ``start_style``, ``list_guides``, ``read_guides(["verify"])`` and
    ``init_deck_workspace(output_format="html")`` all raise ``UnicodeDecodeError``, so the
    whole tool surface was unusable until the user found and deleted that file — with no
    message naming it. The same directory on ``main`` was fine.

    The reported category is ``frontmatter``, because the text the reader hands on is ``""``.
    That names the file in the listing, which is what an author needs; a category of its own
    would be a contract both servers and the Web UI's mirror would have to carry.
    """

    GOOD = "---\ndescription: Mine.\ntags: [composer]\n---\n\nMy rules.\n"

    @pytest.fixture
    def guides(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
        monkeypatch.setenv("SDPM_GUIDES_DIR", str(tmp_path))
        (tmp_path / "good.md").write_text(self.GOOD, encoding="utf-8")
        (tmp_path / "bad.md").write_bytes(b"---\ndescription: Bad.\ntags: [composer]\n---\n\n\xff\n")
        return tmp_path

    def test_the_valid_guide_beside_it_is_still_read(self, guides: Path) -> None:
        collection = guide_collection()
        assert collection["valid"]["good"]["body"].strip() == "My rules."
        assert {i["category"] for i in collection["invalid"] if i["path"].endswith("bad.md")} == {"frontmatter"}

    def test_the_bundled_guides_are_still_there(self, guides: Path) -> None:
        # The failure mode worth naming: an unreadable file in the user's directory taking
        # the project's own guides down with it.
        collection = guide_collection()
        assert "verify" in collection["valid"]
        assert len(collection["valid"]) > 30

    def test_a_directory_named_like_a_guide_is_reported_too(self, guides: Path) -> None:
        # OSError, not UnicodeDecodeError: the same walk, a different errno.
        (guides / "folder.md").mkdir()
        collection = guide_collection()
        assert {i["category"] for i in collection["invalid"] if i["path"].endswith("folder.md")} == {"frontmatter"}
        assert "good" in collection["valid"]

    @pytest.mark.parametrize("call", ["list_guides", "read_guides", "format_notes", "guides_listing"])
    def test_every_reader_still_answers(self, guides: Path, call: str) -> None:
        from sdpm.entry import format_notes, guide_payload
        from sdpm.tools import list_guides, read_guides

        if call == "list_guides":
            assert "error" not in list_guides("composer")
        elif call == "read_guides":
            assert "error" not in read_guides(["verify"])
        elif call == "format_notes":
            assert format_notes("html")
        else:
            assert guide_payload(guide_collection(), {"orchestrator"})["listing"]
