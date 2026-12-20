# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""What the Web UI is told about the organisation pack (sdpm.knowledge.orgpack.pack_view)."""

from test_orgpack_check import _BUILTIN, _pack

from sdpm.knowledge import orgpack
from sdpm.knowledge.orgpack import FolderPackFiles, pack_view, read_pack


def test_pack_view_of_an_installed_pack(tmp_path):
    out = tmp_path / "out"
    orgpack.build(_pack(tmp_path / "src"), out, _BUILTIN)
    view = pack_view(read_pack(FolderPackFiles(out), _BUILTIN, "installed"))

    assert view["pack"] == {"name": "Acme", "version": "2026.12.1", "description": "Acme decks"}
    assert view["defaults"] == {"style": "acme-standard", "template": "acme-16x9", "theme": "acme"}
    assert view["themes"]["hidden"] == []
    [item] = view["themes"]["items"]
    assert (item["id"], item["kind"]) == ("acme", "org")
    assert set(item["chrome"]) == set(item["swatch"]) == {"dark", "light"}
    assert set(item["tokens"]) == {"dark", "light"}
    assert item["tokens"]["dark"] and item["tokens"]["dark"].keys() == item["tokens"]["light"].keys()


def test_pack_view_lists_hidden_themes_sorted(tmp_path):
    policy = "format: 1\nhide:\n  themes: [mono, ink]\n"
    out = tmp_path / "out"
    orgpack.build(_pack(tmp_path / "src", {"policy.yaml": policy}), out, _BUILTIN)
    view = pack_view(read_pack(FolderPackFiles(out), _BUILTIN, "installed"))
    assert view["themes"]["hidden"] == ["ink", "mono"]
    assert view["defaults"] == {"style": None, "template": None, "theme": None}


def test_pack_view_without_a_pack():
    assert pack_view(None) == {
        "pack": None,
        "defaults": {"style": None, "template": None, "theme": None},
        "themes": {"hidden": [], "items": []},
    }
