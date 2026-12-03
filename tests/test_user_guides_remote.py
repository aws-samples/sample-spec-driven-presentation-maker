# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""The user's guides in the cloud: their S3 layout, and how they feed the collection.

Same shape as the style library — one prefix per user in the pptx bucket — and the same
shadowing rule, except that a guide's description and tags live in its own frontmatter,
so there is nothing to list without reading the object.
"""

import re
from pathlib import Path

import pytest

from sdpm.knowledge.reference import GUIDE_SOURCES, RESERVED_GUIDES, build_collection
from shared import user_library
from user_library_fakes import FakeS3

PPTX = "pptx-bucket"


def guide_md(name: str, tags: str = "[orchestrator]", body: str = "Body.\n") -> bytes:
    return f"---\ndescription: {name} does a thing.\ntags: {tags}\n---\n\n{body}".encode()


class TestKeys:
    def test_the_prefix_is_per_user(self) -> None:
        assert user_library.user_guides_prefix("u1") == "user-guides/u1/"

    def test_the_key_keeps_its_layout(self) -> None:
        assert user_library.user_guide_key("u1", "mine") == "user-guides/u1/mine.md"

    def test_it_sits_beside_the_style_and_template_prefixes(self) -> None:
        assert user_library.user_style_key("u1", "mine") == "user-styles/u1/mine.html"
        assert user_library.user_template_s3_key("u1", "mine") == "user-templates/u1/mine.pptx"


class TestListing:
    def test_entries_are_collection_sources_in_name_order(self) -> None:
        s3 = FakeS3({PPTX: {
            "user-guides/u1/beta.md": guide_md("beta"),
            "user-guides/u1/alpha.md": guide_md("alpha"),
        }})
        assert user_library.list_user_guides(s3, PPTX, "u1") == [
            {"name": "alpha", "location": "user-guides/u1/alpha.md", "text": guide_md("alpha").decode()},
            {"name": "beta", "location": "user-guides/u1/beta.md", "text": guide_md("beta").decode()},
        ]

    def test_another_users_guides_are_not_reached(self) -> None:
        s3 = FakeS3({PPTX: {
            "user-guides/u1/mine.md": guide_md("mine"),
            "user-guides/u2/theirs.md": guide_md("theirs"),
        }})
        assert [e["name"] for e in user_library.list_user_guides(s3, PPTX, "u1")] == ["mine"]
        assert [e["name"] for e in user_library.list_user_guides(s3, PPTX, "u2")] == ["theirs"]

    def test_a_user_with_no_guides_gets_an_empty_list(self) -> None:
        assert user_library.list_user_guides(FakeS3({PPTX: {}}), PPTX, "u1") == []

    def test_objects_that_are_not_markdown_are_skipped(self) -> None:
        s3 = FakeS3({PPTX: {
            "user-guides/u1/mine.md": guide_md("mine"),
            "user-guides/u1/notes.txt": b"not a guide",
            "user-guides/u1/": b"",
        }})
        assert [e["name"] for e in user_library.list_user_guides(s3, PPTX, "u1")] == ["mine"]

    def test_the_text_always_comes_back(self) -> None:
        # Unlike a style, a guide has no description to list without reading it.
        s3 = FakeS3({PPTX: {"user-guides/u1/mine.md": guide_md("mine")}})
        assert "tags: [orchestrator]" in user_library.list_user_guides(s3, PPTX, "u1")[0]["text"]


class TestUnreadableObject:
    class BrokenS3(FakeS3):
        def get_object(self, Bucket, Key):
            if Key.endswith("broken.md"):
                raise RuntimeError("AccessDenied")
            return super().get_object(Bucket=Bucket, Key=Key)

    def test_it_is_reported_rather_than_dropped(self) -> None:
        s3 = self.BrokenS3({PPTX: {
            "user-guides/u1/broken.md": guide_md("broken"),
            "user-guides/u1/fine.md": guide_md("fine"),
        }})
        entries = user_library.list_user_guides(s3, PPTX, "u1")
        assert [e["name"] for e in entries] == ["broken", "fine"]
        collection = build_collection([("user", entries)])
        assert sorted(collection["valid"]) == ["fine"]
        assert collection["invalid"] == [{"path": "user-guides/u1/broken.md", "category": "frontmatter"}]


class TestFeedingTheCollection:
    BUNDLED = [{"name": "grid", "location": "/image/guides/grid.md", "text": guide_md("grid").decode()}]

    def test_a_user_guide_shadows_the_bundled_guide_of_that_name(self) -> None:
        s3 = FakeS3({PPTX: {"user-guides/u1/grid.md": guide_md("grid", body="My grid.\n")}})
        collection = build_collection([
            ("user", user_library.list_user_guides(s3, PPTX, "u1")),
            ("builtin", self.BUNDLED),
        ])
        assert collection["valid"]["grid"]["source"] == "user"
        assert collection["valid"]["grid"]["body"] == "My grid.\n"

    def test_a_key_outside_one_path_component_is_reported_with_its_key(self) -> None:
        s3 = FakeS3({PPTX: {"user-guides/u1/sub/x.md": guide_md("x")}})
        collection = build_collection([("user", user_library.list_user_guides(s3, PPTX, "u1"))])
        assert collection["valid"] == {}
        assert collection["invalid"] == [{"path": "user-guides/u1/sub/x.md", "category": "name"}]

    def test_a_dotted_name_is_reported_with_its_key(self) -> None:
        s3 = FakeS3({PPTX: {"user-guides/u1/acme.v2.md": guide_md("acme.v2")}})
        collection = build_collection([("user", user_library.list_user_guides(s3, PPTX, "u1"))])
        assert collection["invalid"] == [{"path": "user-guides/u1/acme.v2.md", "category": "name"}]

    def test_a_bad_tag_is_reported_and_the_bundled_guide_still_wins(self) -> None:
        s3 = FakeS3({PPTX: {"user-guides/u1/grid.md": guide_md("grid", tags="[review]")}})
        collection = build_collection([
            ("user", user_library.list_user_guides(s3, PPTX, "u1")),
            ("builtin", self.BUNDLED),
        ])
        assert collection["valid"]["grid"]["source"] == "builtin"
        assert collection["invalid"] == [{"path": "user-guides/u1/grid.md", "category": "tag-value"}]


class TestTheProductionBuildersLabelTheirGroups:
    """Which label a group carries is what the reservation reads, and nothing guarded it.

    `build_collection` refuses a reserved name from any group but ``"builtin"``, so a user
    group labelled ``"builtin"`` would have its copy of the slide format win — the one thing
    the reservation exists to prevent. Demonstrated: changing
    ``("user", user_library.list_user_guides(...))`` to ``("builtin", ...)`` in
    `servers/remote/server.py` left the whole suite green at 4,178 passed.

    Asserted against the call site's own text. The alternative is importing the remote server
    into the test process, which pulls in the agent runtime for a two-token check; the
    repository already asserts role documents this way.
    """

    #: Every place a collection is built for a caller who has guides of their own.
    BUILDERS = (
        ("servers/remote/server.py", "_guide_collection"),
        ("api/index.py", "_guide_collection"),
        ("sdpm/sdpm/entry.py", "guide_collection"),
    )

    @pytest.mark.parametrize("path,func", BUILDERS)
    def test_each_group_carries_the_label_that_matches_it(self, path: str, func: str) -> None:
        """Bound label-to-expression, because a set of labels cannot see them swapped.

        An earlier version asserted that `"user"` appeared and that every label was one of the
        two. Swapping them satisfies both: `("user", bundled_guide_entries())` left that test
        green, and it makes all four legitimate reserved guides invalid on that surface —
        the opposite half of the same regression, with the same set of labels.
        """
        source = (Path(__file__).parents[1] / path).read_text(encoding="utf-8")
        body = source.split(f"def {func}(")[1].split("\ndef ")[0]
        # Every (label, expression) pair the builder passes to build_collection, in order.
        pairs = re.findall(r'\(\s*"(user|builtin)"\s*,\s*([^\n]+)', body)
        conditional = re.findall(r'"(user|builtin)" if ([^\n]+?) else "(user|builtin)"', body)
        assert pairs or conditional, f"{path}:{func} passes no labelled group"
        for label, expression in pairs:
            names = "user" if label == "user" else "bundled"
            assert names in expression or (label == "user" and "list_user_guides" in expression), \
                f"{path}:{func} labels {expression.strip()!r} as {label!r}"
        for label, _condition, other in conditional:
            # entry.guide_collection picks per directory; the two arms must differ.
            assert {label, other} == set(GUIDE_SOURCES), (label, other)
        assert {label for label, _ in pairs} | {a for a, _, b in conditional} | {
            b for _, _, b in conditional} <= set(GUIDE_SOURCES)
        # And in that order. `build_collection` is first-wins, so two correctly labelled
        # groups passed the other way round silently disable user overrides — the feature
        # itself. Demonstrated: swapping them kept every assertion above true and the whole
        # suite green.
        if pairs:
            assert [label for label, _ in pairs] == ["user", "builtin"], \
                f"{path}:{func} passes its groups in the order {[l for l, _ in pairs]}"

    def test_the_users_guide_wins_through_the_real_remote_builder(self) -> None:
        """The behaviour the labels and their order exist to produce, end to end.

        Asserted through `servers/remote/server.py::_guide_collection` itself rather than a
        reconstruction of it, because the ordering mutation that disabled user overrides was
        invisible to every structural assertion in this class.
        """
        import importlib.util
        import sys
        from types import SimpleNamespace

        root = Path(__file__).parents[1]
        spec = importlib.util.spec_from_file_location(
            "_remote_for_builder_test", root / "servers" / "remote" / "server.py")
        if spec is None or spec.loader is None:
            pytest.skip("the remote server module cannot be loaded here")
        sys.path[:0] = [str(root / "servers" / "remote"), str(root / "shared"), str(root)]
        try:
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
        except Exception as exc:  # the remote surface pulls in the agent runtime
            pytest.skip(f"the remote server module cannot be imported here: {exc}")

        s3 = FakeS3({PPTX: {"user-guides/u1/grid.md": guide_md("grid", body="Mine.\n")}})
        module._storage = SimpleNamespace(_s3=s3, pptx_bucket=PPTX)
        collection = module._guide_collection("u1")
        assert collection["valid"]["grid"]["source"] == "user"
        assert collection["valid"]["grid"]["body"] == "Mine.\n"

    @pytest.mark.parametrize("name", RESERVED_GUIDES)
    def test_the_bundled_group_keeps_the_reserved_names_readable(self, name: str) -> None:
        # The consequence of the swap the test above now catches: bundled guides labelled as
        # the user's make the four reserved names invalid, so the format is unreadable.
        bundled = [{"name": name, "location": f"/image/guides/{name}.md",
                    "text": guide_md(name, body="Theirs.\n").decode()}]
        collection = build_collection([("user", []), ("builtin", bundled)])
        assert collection["valid"][name]["body"] == "Theirs.\n"
        assert collection["invalid"] == []

    @pytest.mark.parametrize("name", RESERVED_GUIDES)
    def test_a_reserved_name_in_the_users_prefix_loses_to_the_bundled_one(self, name: str) -> None:
        # The behaviour the labels above exist to produce, over the real S3 listing path.
        bundled = [{"name": name, "location": f"/image/guides/{name}.md",
                    "text": guide_md(name, body="Theirs.\n").decode()}]
        s3 = FakeS3({PPTX: {f"user-guides/u1/{name}.md": guide_md(name, body="Mine.\n")}})
        collection = build_collection([
            ("user", user_library.list_user_guides(s3, PPTX, "u1")),
            ("builtin", bundled),
        ])
        assert collection["valid"][name]["body"] == "Theirs.\n"
        assert collection["valid"][name]["source"] == "builtin"
        assert collection["invalid"] == [
            {"path": f"user-guides/u1/{name}.md", "category": "reserved-name"}
        ]
        assert collection["warnings"] == []
