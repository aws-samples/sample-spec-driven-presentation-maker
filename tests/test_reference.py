# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""Tests for the shared tool contract (sdpm.tools) reference access
and the remote-specific style listing (tools.reference)."""

from pathlib import Path
from unittest.mock import MagicMock

from sdpm import tools as contract
from tools.reference import list_styles as remote_list_styles


class TestContractReference:
    """Contract reference tools read bundled data from the local filesystem."""

    def test_workflow_readers_are_gone(self):
        # Role documents arrive through the start_* entry tools; the spec is a guide.
        assert not hasattr(contract, "read_workflows")
        assert not hasattr(contract, "list_workflows")

    def test_the_catalogue_is_a_tool_now_not_a_description(self):
        # A description fixed at import time could never carry a user's own guides.
        doc = contract.read_guides.__doc__
        for name in ("design-rules", "hand-edit-sync", "slide-json-spec", "grid", "attachments"):
            assert name not in doc
        assert "list_guides" in doc
        assert contract.list_guides()["bundled_guides"]

    def test_read_slide_spec_as_guide(self):
        result = contract.read_guides(["slide-json-spec"])
        assert set(result) == {"guides_text"}
        assert result["guides_text"].startswith("# Guide: slide-json-spec")
        assert "deck.json" in result["guides_text"]

    def test_read_guides(self):
        result = contract.read_guides(["hand-edit-sync"])
        assert result["guides_text"].startswith("# Guide: hand-edit-sync")

    def test_read_examples_is_gone(self):
        # components/all and patterns were retired; styles are reached via
        # list_styles / apply_style, not a generic example reader.
        assert not hasattr(contract, "read_examples")


def test_reference_vocabulary_is_environment_neutral():
    """Role/fact docs use contract vocabulary, apart from documented CLI setup."""
    references = Path(__file__).parents[1] / "sdpm" / "references"
    roots = [references / name for name in ("workflows", "guides")]
    allowed_cli = {
        references / "guides" / "arch-layout-engine.md",
        references / "guides" / "hand-edit-sync.md",  # diff runs from the checkout (CLI-only)
    }
    banned = ("pptx_builder.py", "uv run", "read_workflows", "init_presentation")

    offenders = []
    for base in roots:
        for path in base.glob("*.md"):
            if path in allowed_cli:
                continue
            found = [token for token in banned if token in path.read_text(encoding="utf-8")]
            if found:
                offenders.append((str(path.relative_to(references)), found))
    assert not offenders

    arch = (references / "guides" / "arch-layout-engine.md").read_text(encoding="utf-8")
    assert arch.count("pptx_builder.py") == 1
    assert "start_presentation" not in arch


class TestRemoteListStyles:
    """Remote list_styles merges bundled styles with user styles from storage."""

    def test_bundled_styles_no_user(self):
        storage = MagicMock()
        result = remote_list_styles(storage=storage, user_id="", include_all=True)
        assert len(result["styles"]) > 0
        assert all(s["source"] == "builtin" for s in result["styles"])
        # No user_id → storage must not be touched
        storage.list_user_styles.assert_not_called()
        storage.get_style_pins.assert_not_called()

    def test_user_styles_merged(self):
        storage = MagicMock()
        storage.list_user_styles.return_value = [
            {"name": "my-style", "description": "My Style", "source": "user"},
        ]
        storage.get_style_pins.return_value = []
        result = remote_list_styles(storage=storage, user_id="u1", include_all=True)
        user = [s for s in result["styles"] if s["source"] == "user"]
        assert len(user) == 1
        assert user[0]["name"] == "my-style"
        assert user[0]["description"] == "My Style"

    def test_pinned_filter_reports_hidden_builtin_names(self):
        storage = MagicMock()
        storage.list_user_styles.return_value = []
        all_builtin = remote_list_styles(storage=storage, user_id="", include_all=True)["styles"]
        assert len(all_builtin) >= 2
        pinned, *others = [s["name"] for s in all_builtin]
        storage.get_style_pins.return_value = [pinned]

        result = remote_list_styles(storage=storage, user_id="u1", include_all=False)
        assert [s["name"] for s in result["styles"]] == [pinned]
        assert result["other_styles"] == others
        assert "hint" in result

    def test_user_style_replaces_bundled_style_of_same_name(self):
        storage = MagicMock()
        all_builtin = remote_list_styles(storage=storage, user_id="", include_all=True)["styles"]
        shadowed = all_builtin[0]["name"]
        storage.list_user_styles.return_value = [
            {"name": shadowed, "description": "Mine", "source": "user"},
        ]
        storage.get_style_pins.return_value = []

        styles = remote_list_styles(storage=storage, user_id="u1", include_all=True)["styles"]
        same = [s for s in styles if s["name"] == shadowed]
        assert same == [{"name": shadowed, "description": "Mine", "source": "user", "pinned": False}]
        assert len(styles) == len(all_builtin)
