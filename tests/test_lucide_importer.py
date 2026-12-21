# SPDX-License-Identifier: MIT-0
"""The Lucide importer: ``plan`` and ``parse_license`` on small inputs, ``install`` with git replaced."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from sdpm.knowledge.assets import rules
from sdpm.knowledge.assets.importers import lucide
from sdpm.knowledge.assets.manifest import label_of, parse_manifest

LICENSE = """ISC License

Copyright (c) 2026 Lucide Icons and Contributors

Permission to use ...

---

The following Lucide icons are derived from the Feather project:

airplay, alert-circle, calendar

The MIT License (MIT) (for the icons listed above)

Copyright (c) 2013-present Cole Bemis

Permission is hereby granted ...
"""

LINE = b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="currentColor"><path d="M0 0"/></svg>'
RECORD = {"repo": lucide.LUCIDE_REPO_URL, "tag": lucide.LUCIDE_TAG, "commit": lucide.LUCIDE_COMMIT,
          "fetchedAt": "2026-12-20T00:00:00Z"}


def _icons():
    return {
        "airplay": {"tags": ["stream", "cast"], "categories": ["multimedia", "connectivity"]},
        "circle-alert": {"categories": ["notifications"], "aliases": [{"name": "alert-circle", "deprecated": True}]},
        "calendar": {"categories": ["time"]},
        "alarm-clock-check": {"categories": ["$extends:alarm-clock"], "aliases": ["alarm-check"]},
        "alarm-clock": {"categories": ["time", "devices"]},
    }


def _categories():
    return {"multimedia": {"title": "Multimedia"}, "connectivity": {"title": "Connectivity"},
            "notifications": {"title": "Notifications"}, "time": {"title": "Time & calendar"},
            "devices": {"title": " Devices "}}


def _plan(icons=None, categories=None, svgs=None, license_text=LICENSE):
    icons = _icons() if icons is None else icons
    svgs = {name: LINE for name in icons} if svgs is None else svgs
    return lucide.plan(icons, _categories() if categories is None else categories, svgs, license_text, RECORD)


def _items(result):
    return result.manifest["assets"]


# --- parse_license -----------------------------------------------------------------------


def test_parse_license_reads_the_three_parts():
    isc, mit, names = lucide.parse_license(LICENSE)
    assert isc == "Copyright (c) 2026 Lucide Icons and Contributors"
    assert mit == "Copyright (c) 2013-present Cole Bemis"
    assert names == ["airplay", "alert-circle", "calendar"]


def test_parse_license_skips_blank_lines_after_the_heading_and_stops_at_the_next():
    text = LICENSE.replace("project:\n\nairplay, alert-circle, calendar\n",
                           "project:\n\n\nairplay, alert-circle,\ncalendar\n\nnot, a, name\n")
    assert lucide.parse_license(text)[2] == ["airplay", "alert-circle", "calendar"]


@pytest.mark.parametrize("text", [
    LICENSE.replace("derived from the Feather project", "from elsewhere"),
    LICENSE.replace("airplay, alert-circle, calendar", ""),
    LICENSE.replace("Copyright (c) 2013-present Cole Bemis", "Cole Bemis"),
    LICENSE.replace("Copyright", "(c)"),
])
def test_parse_license_without_a_part_is_an_error(text):
    with pytest.raises(ValueError):
        lucide.parse_license(text)


@pytest.mark.parametrize("line, holder", [
    ("Copyright (c) 2013-present Cole Bemis", "Cole Bemis"),
    ("Copyright (c) 2013-2024 Cole Bemis", "Cole Bemis"),
    ("Copyright (c) 2013 Cole Bemis", "Cole Bemis"),
    ("Copyright 2013 Cole Bemis", "Cole Bemis"),
])
def test_the_copyright_holder_drops_the_word_and_the_years(line, holder):
    assert lucide._holder(line) == holder


# --- plan --------------------------------------------------------------------------------


def test_the_manifest_top_level():
    manifest = _plan().manifest
    assert (manifest["format"], manifest["source"], manifest["license"], manifest["kind"]) == (
        "sdpm-assets/2", "lucide", "ISC", "icon")
    assert manifest["description"] == lucide.DESCRIPTION
    assert manifest["attrs"] == {"sdpm": {"importer": lucide.IMPORTER_VERSION},
                                 "lucide": {**RECORD, "icons": 5, "skipped": 0, "unknownCategories": 0}}
    parsed = parse_manifest(manifest, default_source="lucide")
    assert parsed.problems == [] and len(parsed.items) == 5


def test_keys_files_and_aspect_ratio():
    result = _plan(svgs={**{n: LINE for n in _icons()}, "calendar": LINE.replace(b"0 0 24 24", b"0 0 24 12")})
    items = _items(result)
    assert sorted(items) == sorted(_icons())
    assert items["airplay"]["file"] == "airplay.svg" and items["airplay"]["aspectRatio"] == 1
    assert items["calendar"]["aspectRatio"] == 2
    assert sorted(result.files) == sorted(f"{n}.svg" for n in _icons())
    no_viewbox = _plan(svgs={**{n: LINE for n in _icons()}, "calendar": b'<svg fill="none"><path d="M0 0"/></svg>'})
    assert "aspectRatio" not in _items(no_viewbox)["calendar"]


def test_tags_are_the_category_titles_with_extends_expanded_and_never_lucide_s_keywords():
    items = _items(_plan())
    assert items["airplay"]["tags"] == ["Multimedia", "Connectivity"]
    assert items["alarm-clock-check"]["tags"] == ["Time & calendar", "Devices"]
    words = {w for item in items.values() for field in ("tags", "aliases") for w in item.get(field, [])}
    assert not words & {"stream", "cast"}


def test_extends_cycles_and_depth_are_cut():
    icons = {"a": {"categories": ["$extends:b", "time"]}, "b": {"categories": ["$extends:a", "devices"]}}
    items = _items(_plan(icons=icons, license_text=LICENSE.replace("airplay, alert-circle, calendar", "a")))
    assert items["a"]["tags"] == ["Devices", "Time & calendar"]
    chain = {f"i{n}": {"categories": [f"$extends:i{n + 1}"]} for n in range(12)}
    chain["i12"] = {"categories": ["time"]}
    items = _items(_plan(icons=chain, license_text=LICENSE.replace("airplay, alert-circle, calendar", "i0")))
    assert items["i11"]["tags"] == ["Time & calendar"] and "tags" not in items["i0"]


def test_a_category_without_a_title_is_counted_and_the_icon_kept():
    categories = {**_categories(), "devices": {"title": ""}}
    categories.pop("multimedia")
    result = _plan(categories=categories)
    assert result.unknown_categories == 3  # airplay (multimedia), alarm-clock and alarm-clock-check (devices)
    assert _items(result)["airplay"]["tags"] == ["Connectivity"]
    assert result.manifest["attrs"]["lucide"]["unknownCategories"] == 3


def test_aliases_are_the_key_then_the_earlier_names():
    icons = {
        "circle-alert": {"aliases": [{"name": "alert-circle"}, {"name": " Alert-Circle "}, {"name": "circle-alert"}]},
        "arrow-down-1-0": {"aliases": ["arrow-down-10", "ARROW-DOWN-1-0", "  ", 3, {"name": None}]},
        "calendar": {},
        "airplay": {"aliases": [{"name": "Airplay"}]},
    }
    result = _plan(icons=icons, license_text=LICENSE.replace("airplay, alert-circle, calendar", "calendar"))
    items = _items(result)
    assert items["circle-alert"]["aliases"] == ["circle-alert", "alert-circle"]
    assert items["arrow-down-1-0"]["aliases"] == ["arrow-down-1-0", "arrow-down-10"]
    assert "aliases" not in items["calendar"] and "aliases" not in items["airplay"]
    assert result.dropped == 2
    for key, item in items.items():
        assert label_of(key, item.get("aliases", [])) == key
        assert rules.normalize_aliases(item.get("aliases", []), key=key) == item.get("aliases", [])


def test_aliases_over_the_limits_are_dropped_and_counted():
    old = ["x" * 201] + [f"old-{n}" for n in range(60)]
    result = _plan(icons={"calendar": {"aliases": old}}, license_text=LICENSE.replace("airplay, alert-circle, ", ""))
    aliases = _items(result)["calendar"]["aliases"]
    assert len(aliases) == 50 and aliases[:2] == ["calendar", "old-0"]
    assert result.dropped == 1 + 11


@pytest.mark.parametrize("svg, reason", [
    (None, "no SVG"),
    (b"\xff\xfe<svg/>", "SVG is not UTF-8"),
    (b"<html/>", "not an SVG"),
    (b'<svg><script>alert(1)</script></svg>', "SVG has active or external content"),
    (b'<svg><foreignObject/></svg>', "SVG has active or external content"),
    (b'<svg onload="x()"/>', "SVG has active or external content"),
    (b'<svg><image href="https://example.com/x.png"/></svg>', "SVG has active or external content"),
    (b"<svg>" + b" " * lucide.MAX_SVG_BYTES + b"</svg>", "SVG larger than 1024 KB"),
])
def test_an_icon_with_an_svg_it_cannot_take_is_skipped(svg, reason):
    svgs = {name: LINE for name in _icons()}
    svgs["alarm-clock"] = svg
    if svg is None:
        del svgs["alarm-clock"]
    result = _plan(svgs=svgs)
    assert "alarm-clock" not in _items(result) and "alarm-clock.svg" not in result.files
    assert result.skipped == [("alarm-clock", reason)]
    assert result.manifest["attrs"]["lucide"]["skipped"] == 1


def test_an_icon_with_a_bad_key_or_json_is_skipped():
    icons = {**_icons(), "bad:key": {}, "broken": None, "list": [1]}
    result = _plan(icons=icons)
    assert dict(result.skipped) == {"bad:key": "not a valid asset key", "broken": "icon JSON is not an object",
                                    "list": "icon JSON is not an object"}
    assert len(_items(result)) == 5


def test_icons_derived_from_feather_are_mit_by_key_or_by_earlier_name():
    items = _items(_plan())
    feather = {"license": "MIT", "creditText": "Copyright (c) 2013-present Cole Bemis", "copyrightHolder": "Cole Bemis"}
    for key in ("airplay", "calendar", "circle-alert"):  # circle-alert by its earlier name alert-circle
        assert {k: items[key][k] for k in feather} == feather
    for key in ("alarm-clock", "alarm-clock-check"):
        assert not {"license", "creditText", "copyrightHolder"} & set(items[key])


def test_a_key_and_its_earlier_name_both_listed_count_as_one_icon():
    text = LICENSE.replace("airplay, alert-circle, calendar", "airplay, alert-circle, circle-alert, calendar")
    assert _items(_plan(license_text=text))["circle-alert"]["license"] == "MIT"


@pytest.mark.parametrize("names, message", [
    ("airplay, nothing-like-it", "matches no icon"),
    ("airplay, shared", "matches 2 icons"),
])
def test_a_feather_name_that_matches_no_icon_or_two_is_an_error(names, message):
    icons = {**_icons(), "one": {"aliases": ["shared"]}, "two": {"aliases": ["shared"]}}
    with pytest.raises(ValueError, match=message):
        _plan(icons=icons, license_text=LICENSE.replace("airplay, alert-circle, calendar", names))


def test_a_license_without_the_feather_list_is_an_error():
    with pytest.raises(ValueError, match="^LICENSE: "):
        _plan(license_text="ISC License\n\nCopyright (c) 2026 Lucide\n")


def test_no_icons_is_an_error():
    with pytest.raises(ValueError):
        _plan(icons={}, license_text=LICENSE)


# --- install -----------------------------------------------------------------------------


def _fake_git(monkeypatch, *, commit=lucide.LUCIDE_COMMIT, icons=None):
    calls = []

    def run_git(args, cwd=None):
        calls.append(list(args))
        if args[1] == "clone":
            repo = Path(args[-1])
            (repo / "icons").mkdir(parents=True)
            (repo / "categories").mkdir()
            (repo / "LICENSE").write_text(LICENSE, encoding="utf-8")
            for name, meta in (_icons() if icons is None else icons).items():
                (repo / "icons" / f"{name}.json").write_text(json.dumps(meta), encoding="utf-8")
                (repo / "icons" / f"{name}.svg").write_bytes(LINE)
            for cid, data in _categories().items():
                (repo / "categories" / f"{cid}.json").write_text(json.dumps(data), encoding="utf-8")
            return ""
        if args[-1] == "HEAD":
            return commit + "\n"
        return ""

    monkeypatch.setattr(lucide, "_run_git", run_git)
    return calls


def test_install_clones_the_tag_and_writes_the_files_then_the_manifest(tmp_path, monkeypatch):
    calls = _fake_git(monkeypatch)
    from sdpm.knowledge.assets import importers

    written = []
    real = importers.write_file

    def recording(destination, name, data):
        written.append(name)
        return real(destination, name, data)

    monkeypatch.setattr(lucide, "write_file", recording)
    monkeypatch.setattr(importers, "write_file", recording)  # write_catalog's
    result = lucide.install(tmp_path / "lucide")
    clone = calls[0]
    assert clone[:5] == ["git", "clone", "--config", "core.autocrlf=false", "--depth=1"]
    assert clone[clone.index("--branch") + 1] == "1.94.0" and lucide.LUCIDE_REPO_URL in clone
    assert calls[1][-4:] == ["sparse-checkout", "set", "icons", "categories"]
    assert calls[2][-2:] == ["rev-parse", "HEAD"]
    assert written[-1] == "manifest.json" and written[-2] == "LICENSE.txt"
    assert sorted(written[:-2]) == sorted(f"{n}.svg" for n in _icons())
    dest = tmp_path / "lucide"
    assert (dest / "LICENSE.txt").read_text(encoding="utf-8") == LICENSE
    assert (dest / "calendar.svg").read_bytes() == LINE
    manifest = json.loads((dest / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["attrs"]["lucide"]["commit"] == lucide.LUCIDE_COMMIT and len(manifest["assets"]) == 5
    assert result == {"source": "lucide", "count": 5, "skipped": 0, "manifest": str(dest / "manifest.json")}


def test_install_stops_on_another_commit_and_keeps_the_previous_catalog(tmp_path, monkeypatch):
    dest = tmp_path / "lucide"
    dest.mkdir()
    (dest / "manifest.json").write_text("previous", encoding="utf-8")
    _fake_git(monkeypatch, commit="0" * 40)
    with pytest.raises(RuntimeError, match="lucide: tag 1.94.0 is at 0{40}, expected 4efd7845"):
        lucide.install(dest)
    assert (dest / "manifest.json").read_text(encoding="utf-8") == "previous"
    assert sorted(p.name for p in dest.iterdir()) == ["manifest.json"]


def test_install_stops_when_the_license_does_not_match(tmp_path, monkeypatch):
    _fake_git(monkeypatch, icons={"calendar": {}})
    with pytest.raises(RuntimeError, match="^lucide LICENSE: "):
        lucide.install(tmp_path / "lucide")
    assert not (tmp_path / "lucide" / "manifest.json").exists()


def test_run_git_runs_git_with_the_timeout(monkeypatch):
    seen = {}

    def fake_run(args, **kwargs):
        seen.update(kwargs, args=args)
        return subprocess.CompletedProcess(args, 0, stdout="out", stderr="")

    monkeypatch.setattr(lucide.subprocess, "run", fake_run)
    assert lucide._run_git(["git", "status"]) == "out"
    assert seen["check"] is True and seen["timeout"] == lucide.GIT_TIMEOUT and seen["args"] == ["git", "status"]
