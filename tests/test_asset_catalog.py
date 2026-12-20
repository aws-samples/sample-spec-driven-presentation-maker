# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""Asset catalog search, resolution and source listing on an isolated catalog.

``sdpm.knowledge.assets`` merges manifests from four places (config
``extra_sources``, built-in, legacy ``icons/``, user-local). Every test here
replaces all four (and state.json's disabled sources) with a tmp catalog, so results do not depend on whether the
real icon packs are downloaded on the machine running the tests.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import sdpm.knowledge.assets as assets
from sdpm import config
from sdpm.knowledge.assets.manifest import dump_manifest, parse_manifest
from sdpm.knowledge.orgpack import local
from test_orgpack_build import _zip
from test_orgpack_check import _BUILTIN, _changed_svg, _pack


def _manifest(dir_path: Path, icons: list[dict], **extra) -> Path:
    dir_path.mkdir(parents=True, exist_ok=True)
    path = dir_path / "manifest.json"
    path.write_text(json.dumps({"icons": icons, **extra}))
    return path


def _v2(dir_path: Path, source: str, items: dict[str, dict], files=(), **top) -> Path:
    """A v2 manifest of ``items`` plus the files it names (or ``files``)."""
    dir_path.mkdir(parents=True, exist_ok=True)
    for file in files or [i["file"] for i in items.values()]:
        (dir_path / file).parent.mkdir(parents=True, exist_ok=True)
        (dir_path / file).write_text("<svg/>")
    path = dir_path / "manifest.json"
    path.write_text(json.dumps(dump_manifest(source=source, items=items, **top)))
    return path


@pytest.fixture
def catalog(monkeypatch, tmp_path):
    """Built-in dir with two sources, empty user dir, no extra sources."""
    builtin = tmp_path / "skill" / "assets"
    aws = builtin / "aws"
    _manifest(aws, [
        {"name": "AWS Lambda", "file": "lambda.svg", "type": "service", "category": "compute",
         "tags": ["serverless", "function"], "description": "Run code"},
        {"name": "Lambda Function", "file": "res/lambda-fn.svg", "type": "resource", "tags": ["serverless"]},
        {"name": "Amazon S3", "file": "s3.svg", "type": "service", "tags": ["object storage"],
         "aspectRatio": 2},
        {"name": "Arrow", "file": "arrow.svg", "type": "shape"},
        {"name": "Logo Light", "file": "logo_light.svg"},
        {"name": "Logo Dark", "file": "logo_dark.svg"},
    ], source="aws", description="AWS icons", recolorProtected={"when": {"type": ["service"]}})
    for f in ("lambda.svg", "s3.svg", "arrow.svg", "logo_light.svg", "logo_dark.svg"):
        (aws / f).write_text("<svg/>")
    (aws / "res").mkdir()
    (aws / "res" / "lambda-fn.svg").write_text("<svg/>")
    (aws / "orphan.png").write_bytes(b"png")  # on disk, not in the manifest

    material = builtin / "material"
    _manifest(material, [{"name": "Person", "file": "person.svg", "tags": ["user"]}])
    (material / "person.svg").write_text("<svg/>")

    user_dir = tmp_path / "user"
    extra: list[dict] = []
    monkeypatch.setattr(assets, "ASSETS_DIR", builtin)
    monkeypatch.setattr(assets, "get_user_config_dir", lambda: user_dir)
    disabled: list[str] = []
    monkeypatch.setattr(assets, "get_extra_sources", lambda: extra)
    monkeypatch.setattr(assets, "get_disabled_asset_sources", lambda: list(disabled))
    monkeypatch.setattr(assets, "_manifest_cache", None)
    yield {"builtin": builtin, "user": user_dir, "extra": extra, "disabled": disabled, "tmp": tmp_path}
    assets._manifest_cache = None


def _refs(result):
    return [m["ref"] for m in result["matches"]]


def _search(*args, **kwargs):
    """``search_assets``' results (the answer's ``results``)."""
    return assets.search_assets(*args, **kwargs)["results"]


# ---------------------------------------------------------------------------
# search_assets
# ---------------------------------------------------------------------------

class TestSearch:
    def test_matches_are_ordered_by_name_length(self, catalog):
        [res] = _search("lambda")
        assert _refs(res) == ["assets:aws/lambda", "assets:aws/res/lambda-fn"]
        assert res["total"] == 2
        top = res["matches"][0]
        assert (top["type"], top["description"]) == ("service", "Run code") and "category" not in top

    def test_tags_select_assets_and_query_words_do_not_match_them(self, catalog):
        assert _search("object-storage")[0]["total"] == 0
        listing = assets.search_assets([], tag_filter=" Object Storage ")["listing"]
        assert listing == {"total": 1, "items": [{"ref": "assets:aws/s3", "label": "Amazon S3"}]}
        [res] = _search("amazon s3", tag_filter=["object storage"])
        assert _refs(res) == ["assets:aws/s3"]
        assert res["matches"][0]["size_hint"] == "w:100 h:50"
        assert res["matches"][0]["tags"] == ["object storage"]

    def test_search_assets_returns_the_whole_answer(self, catalog):
        assert set(assets.search_assets("lambda")) == {"results"}
        assert set(assets.search_assets([], source_filter="material")) == {"listing"}
        sources = assets.search_assets([])
        assert [(r["source"], r["count"]) for r in sources["sources"]] == [("aws", 6), ("material", 1)]
        with pytest.raises(ValueError, match="tag_filter 'nope' is not a tag of any enabled source"):
            assets.search_assets([], tag_filter="nope")
        with pytest.raises(ValueError, match="limit must be an integer from 1 to 100"):
            assets.search_assets("lambda", limit=0)

    def test_multiple_queries_give_one_result_each(self, catalog):
        out = _search(["lambda", "person"])
        assert [r["query"] for r in out] == ["lambda", "person"]
        assert _refs(out[1]) == ["assets:material/person"]

    def test_the_words_of_one_query_must_all_match(self, catalog):
        assert _refs(_search("lambda function")[0]) == ["assets:aws/res/lambda-fn"]
        assert _refs(_search("lambda run")[0]) == ["assets:aws/lambda"]
        assert _search("lambda person")[0]["total"] == 0

    def test_a_service_does_not_rank_before_a_shorter_name(self, catalog):
        _v2(catalog["builtin"] / "vendor", "vendor", {
            "svc": {"file": "svc.svg", "aliases": ["Queue Service Long"], "attrs": {"vendor": {"type": "service"}}},
            "res": {"file": "res.svg", "aliases": ["Queue"], "attrs": {"vendor": {"type": "resource"}}},
        })
        assert _refs(_search("queue")[0]) == ["assets:vendor/res", "assets:vendor/svc"]

    def test_kind_filter_matches_kind_and_keeps_assets_without_one(self, catalog):
        _v2(catalog["builtin"] / "vendor", "vendor", {
            "arrow-icon": {"file": "a.svg", "aliases": ["Arrow Icon"], "kind": "icon"},
            "arrow-diagram": {"file": "b.svg", "aliases": ["Arrow Diagram"], "kind": "diagram"},
        })
        assert _refs(_search("arrow", kind_filter="icon")[0]) == ["assets:aws/arrow", "assets:vendor/arrow-icon"]
        assert _refs(_search("arrow", kind_filter="diagram")[0]) == [
            "assets:aws/arrow", "assets:vendor/arrow-diagram"]
        with pytest.raises(ValueError, match="kind_filter 'shape'"):
            _search("arrow", kind_filter="shape")

    def test_source_filter(self, catalog):
        assert _search("person", source_filter="aws")[0]["matches"] == []
        with pytest.raises(ValueError, match="source_filter 'nope'"):
            _search("person", source_filter="nope")

    def test_theme_filter_ignores_names(self, catalog):
        _v2(catalog["builtin"] / "vendor", "vendor", {
            "Res_IoT_Thing_Lightbulb_48": {"file": "Res_IoT_Thing_Lightbulb_48.svg", "aliases": ["Thing Lightbulb"]},
            "Arch_Lightsail_48": {"file": "Arch_Lightsail_48.svg", "aliases": ["Amazon Lightsail"]},
            "dark-mode": {"file": "dark-mode.svg", "aliases": ["Dark Mode"]},
            "Res_Thing_Dark_48": {"file": "Res_Thing_Dark_48.svg", "aliases": ["Thing Dark"]},
        })
        everything = ["assets:aws/logo_dark", "assets:aws/logo_light"]
        for theme in ("light", "dark"):
            assert sorted(_refs(_search("logo", theme_filter=theme)[0])) == everything
            light, dark = _search(["light", "dark"], theme_filter=theme, source_filter="vendor")
            assert (len(light["matches"]), len(dark["matches"])) == (2, 2)
            assert len(_search("thing", theme_filter=theme, source_filter="vendor")[0]["matches"]) == 2

    def test_theme_filter_uses_background(self, catalog):
        _v2(catalog["builtin"] / "brand", "brand", {
            "mark-on-dark": {"file": "a.svg", "aliases": ["Mark"], "background": "dark"},
            "mark-on-light": {"file": "b.svg", "aliases": ["Mark"], "background": "light"},
            "mark-on-both": {"file": "d.svg", "aliases": ["Mark"], "background": "both"},
            "mark": {"file": "c.svg", "aliases": ["Mark"]},
        })
        assert sorted(_refs(_search("mark", theme_filter="dark")[0])) == [
            "assets:brand/mark", "assets:brand/mark-on-both", "assets:brand/mark-on-dark"]
        assert sorted(_refs(_search("mark", theme_filter="light")[0])) == [
            "assets:brand/mark", "assets:brand/mark-on-both", "assets:brand/mark-on-light"]
        with pytest.raises(ValueError, match="theme_filter 'sepia'"):
            _search("mark", theme_filter="sepia")
        assert len(_search("mark")[0]["matches"]) == 4

    def test_aliases_match_like_tags(self, catalog):
        _v2(catalog["builtin"] / "vendor", "vendor", {
            "Arch_Amazon-Simple-Storage-Service_48": {
                "file": "Arch_Amazon-Simple-Storage-Service_48.svg",
                "aliases": ["Amazon Simple Storage Service", "S3"], "tags": ["object"],
            },
        })
        assert _refs(_search("s3", source_filter="vendor")[0]) == [
            "assets:vendor/Arch_Amazon-Simple-Storage-Service_48"]

    def test_type_comes_from_the_source_attrs(self, catalog):
        _v2(catalog["builtin"] / "vendor", "vendor", {
            "q": {"file": "q.svg", "aliases": ["Queue"], "attrs": {
                "vendor": {"type": "service", "category": "integration"}, "other": {"type": "resource"}}},
        })
        [match] = _search("queue")[0]["matches"]
        assert match["type"] == "service" and "category" not in match

    def test_a_key_other_than_the_file_name_resolves(self, catalog):
        _v2(catalog["builtin"] / "brand", "brand", {"brand/logo-dark": {"file": "files/x1.svg", "aliases": ["Logo"]}})
        target = catalog["builtin"] / "brand" / "files" / "x1.svg"
        assert assets.resolve_asset_path("assets:brand/brand/logo-dark") == target
        assert _refs(_search("logo", source_filter="brand")[0]) == ["assets:brand/brand/logo-dark"]
        assert assets.is_recolor_protected("assets:brand/brand/logo-dark") is False

    def test_limit_keeps_total(self, catalog):
        [res] = _search("lambda", limit=1)
        assert len(res["matches"]) == 1 and res["total"] == 2

    def test_no_catalog_raises(self, catalog, monkeypatch):
        monkeypatch.setattr(assets, "ASSETS_DIR", catalog["tmp"] / "none")
        monkeypatch.setattr(assets, "_manifest_cache", None)
        assert assets.assets_installed() is False
        with pytest.raises(assets.AssetsNotInstalledError) as exc:
            _search("x")
        assert exc.value.install_command in str(exc.value)

    def test_print_search_results(self, catalog, capsys):
        assets.print_search_results(assets.search_assets("lambda", limit=1), limit=1)
        out = capsys.readouterr().out
        assert "# lambda" in out
        assert "AWS Lambda [service]  tags: serverless, function" in out
        assert "... and 1 more" in out
        assert "Run code" in out and "assets:aws/lambda" in out
        assert "Showing 1 of 2" in out

    def test_print_a_listing_and_the_sources(self, catalog, capsys):
        assets.print_search_results(assets.search_assets([], tag_filter="serverless", limit=1), limit=1)
        out = capsys.readouterr().out
        assert out.splitlines() == [
            "# 2 assets", "  AWS Lambda", "    assets:aws/lambda",
            "  Showing 1 of 2: add queries or a filter, or raise limit."]
        assets.print_search_results(assets.search_assets([]))
        out = capsys.readouterr().out
        assert "# aws (builtin, 6)\n  AWS icons\n  tags: serverless, function, object storage" in out
        assert "# material (builtin, 1)\n  tags: user" in out


# ---------------------------------------------------------------------------
# resolve_asset_path / check / recolor protection
# ---------------------------------------------------------------------------

class TestResolve:
    @pytest.mark.parametrize("ref", [
        "assets:aws/lambda", "assets:aws/lambda.svg", "icons:lambda", "lambda", "assets:lambda",
    ])
    def test_ref_spellings(self, catalog, ref):
        assert assets.resolve_asset_path(ref) == catalog["builtin"] / "aws" / "lambda.svg"

    def test_manifest_subdirectory(self, catalog):
        assert assets.resolve_asset_path("assets:aws/res/lambda-fn") == \
            catalog["builtin"] / "aws" / "res" / "lambda-fn.svg"

    def test_file_outside_manifest_found_by_directory_scan(self, catalog):
        assert assets.resolve_asset_path("assets:aws/orphan") == catalog["builtin"] / "aws" / "orphan.png"
        assert assets.resolve_asset_path("orphan") == catalog["builtin"] / "aws" / "orphan.png"

    def test_unknown_asset(self, catalog, capsys):
        with pytest.raises(FileNotFoundError):
            assets.resolve_asset_path("assets:aws/nope")
        with pytest.raises(FileNotFoundError):
            assets.resolve_asset_path("assets:missing-source/nope")
        with pytest.raises(FileNotFoundError):
            assets.resolve_asset_path("icons:nope")
        assert "Asset not found: nope" in capsys.readouterr().err
        assert assets.check_asset_exists("icons:nope") is False
        assert assets.check_asset_exists("icons:lambda") is True

    def test_nothing_installed_raises_install_hint(self, catalog, monkeypatch):
        monkeypatch.setattr(assets, "ASSETS_DIR", catalog["tmp"] / "none")
        monkeypatch.setattr(assets, "_manifest_cache", None)
        with pytest.raises(assets.AssetsNotInstalledError):
            assets.resolve_asset_path("icons:lambda")

    def test_recolor_protection_by_type(self, catalog):
        assert assets.is_recolor_protected("assets:aws/lambda") is True
        assert assets.is_recolor_protected("icons:lambda-fn") is False  # resource type
        assert assets.is_recolor_protected("assets:aws/nope") is False
        assert assets.is_recolor_protected("lambda") is False  # bare names are never protected

    def test_recolor_protection_flag(self):
        assert assets.recolor_protected(True, None) is True
        assert assets.recolor_protected(False, "service") is False
        assert assets.recolor_protected({"when": {}}, "service") is False

    def test_extra_source_recolor_override_replaces_the_manifest(self, catalog):
        files = catalog["tmp"] / "corp"
        _manifest(files, [{"name": "S", "file": "s.svg", "type": "service"},
                          {"name": "R", "file": "r.svg", "type": "resource"}],
                  source="corp", recolorProtected=True)
        (files / "s.svg").write_text("<svg/>")
        (files / "r.svg").write_text("<svg/>")
        catalog["extra"].append({"manifest": str(files / "manifest.json"),
                                 "recolorProtected": {"when": {"type": ["resource"]}}})
        assert assets.is_recolor_protected("assets:corp/r") is True
        assert assets.is_recolor_protected("assets:corp/s") is False


# ---------------------------------------------------------------------------
# Source priority and listing
# ---------------------------------------------------------------------------

class TestSources:
    def test_extra_source_wins_and_is_listed(self, catalog):
        files = catalog["tmp"] / "corp-files"
        files.mkdir()
        (files / "lambda.svg").write_text("<svg id='corp'/>")
        manifest = _manifest(catalog["tmp"] / "corp-meta",
                             [{"name": "Corp Lambda", "file": "lambda.svg"}],
                             description="Corporate")
        catalog["extra"].append({"manifest": str(manifest), "source": "corp",
                                 "files_dir": str(files), "recolorProtected": True})
        assert assets.resolve_asset_path("icons:lambda") == files / "lambda.svg"
        assert assets.is_recolor_protected("icons:lambda") is True
        listed = {s["source"]: s for s in assets.list_sources()}
        assert listed["corp"] == {"source": "corp", "count": 1, "description": "Corporate"}
        assert listed["aws"]["description"] == "AWS icons"
        assert listed["material"] == {"source": "material", "count": 1, "description": ""}

    def test_extra_source_files_found_without_manifest_entry(self, catalog):
        meta = catalog["tmp"] / "corp2"
        manifest = _manifest(meta, [])
        (meta / "badge.png").write_bytes(b"png")
        catalog["extra"].append({"manifest": str(manifest)})
        assert assets.resolve_asset_path("badge") == meta / "badge.png"

    def test_user_local_source_description_and_scan(self, catalog):
        user_src = catalog["user"] / "assets" / "mine"
        _manifest(user_src, [{"name": "Mine", "file": "mine.svg"}], description="My icons")
        (user_src / "loose.svg").write_text("<svg/>")
        listed = {s["source"]: s for s in assets.list_sources()}
        assert listed["mine"]["description"] == "My icons"
        assert assets.resolve_asset_path("loose") == user_src / "loose.svg"

    def test_legacy_icons_directory(self, catalog):
        legacy = catalog["builtin"].parent / "icons"
        _manifest(legacy, [{"name": "Old", "file": "old.svg"}])
        (legacy / "old.svg").write_text("<svg/>")
        (legacy / "older.png").write_bytes(b"png")
        assert {s["source"] for s in assets.list_sources()} >= {"icons-legacy"}
        assert assets.resolve_asset_path("icons:old") == legacy / "old.svg"
        assert assets.resolve_asset_path("older") == legacy / "older.png"

    def test_manifests_are_cached_until_invalidated(self, catalog):
        first = assets._load_manifests()
        assert assets._load_manifests() is first


# ---------------------------------------------------------------------------
# Kinds, load order and names without a source
# ---------------------------------------------------------------------------

def _web_ui_source(root: Path, source: str, icons: list[dict], files=()) -> Path:
    """A user-local source as the Web UI writes it (managedBy: sdpm)."""
    src = root / source
    _manifest(src, icons, source=source, managedBy="sdpm", recolorProtected=True)
    for f in files:
        (src / f).write_text("<svg/>")
    return src


class TestKinds:
    def test_kinds_and_load_order(self, catalog):
        corp = _manifest(catalog["tmp"] / "corp", [{"name": "C", "file": "c.svg"}], source="corp")
        catalog["extra"].append({"manifest": str(corp)})
        legacy = catalog["builtin"].parent / "icons"
        _manifest(legacy, [{"name": "Old", "file": "old.svg"}])
        _web_ui_source(catalog["user"] / "assets", "brand", [{"name": "logo", "file": "logo.svg"}])
        _manifest(catalog["user"] / "assets" / "hand", [{"name": "H", "file": "h.svg"}])
        order = [(m["_source"], m["_kind"]) for m in assets._load_manifests()]
        firsts = list(dict.fromkeys(order))
        assert firsts == [("corp", "external"), ("aws", "builtin"), ("material", "builtin"),
                          ("icons-legacy", "builtin"), ("brand", "user"), ("hand", "external")]

    def test_bare_names_do_not_resolve_web_ui_assets(self, catalog):
        brand = _web_ui_source(catalog["user"] / "assets", "brand",
                               [{"name": "logo", "file": "logo.svg"}], files=["logo.svg", "loose.svg"])
        assert assets.resolve_asset_path("assets:brand/logo") == brand / "logo.svg"
        for ref in ("assets:logo", "icons:logo", "logo", "loose", "icons:loose"):
            with pytest.raises(FileNotFoundError):
                assets.resolve_asset_path(ref)
            assert assets.asset_kind(ref) is None
        # A hand-placed source with the same name still resolves by bare name.
        hand = catalog["user"] / "assets" / "hand"
        _manifest(hand, [{"name": "Logo", "file": "logo.svg"}])
        (hand / "logo.svg").write_text("<svg/>")
        (hand / "loose.svg").write_text("<svg/>")
        assets.invalidate_manifest_cache()
        for ref in ("assets:logo", "icons:logo", "logo"):
            assert assets.resolve_asset_path(ref) == hand / "logo.svg"
        assert assets.resolve_asset_path("loose") == hand / "loose.svg"
        assert assets.resolve_asset_path("assets:brand/logo") == brand / "logo.svg"

    def test_hand_placed_source_without_manifest_is_external(self, catalog):
        loose = catalog["user"] / "assets" / "plain"
        loose.mkdir(parents=True)
        (loose / "thing.png").write_bytes(b"png")
        assert assets._user_local_dir_kind(loose) == "external"
        assert assets.resolve_asset_path("thing") == loose / "thing.png"
        assert assets.asset_kind("thing") == "external"

    def test_asset_kind(self, catalog):
        _web_ui_source(catalog["user"] / "assets", "brand", [{"name": "logo", "file": "logo.svg"}],
                       files=["logo.svg"])
        files = catalog["tmp"] / "corp"
        _manifest(files, [{"name": "C", "file": "c.svg"}], source="corp")
        (files / "c.svg").write_text("<svg/>")
        catalog["extra"].append({"manifest": str(files / "manifest.json")})
        assert assets.asset_kind("assets:aws/lambda") == "builtin"
        assert assets.asset_kind("assets:aws/orphan") == "builtin"  # direct file in the built-in dir
        assert assets.asset_kind("assets:brand/logo") == "user"
        assert assets.asset_kind("assets:corp/c") == "external"
        assert assets.asset_kind("c") == "external"
        assert assets.asset_kind("assets:aws/nope") is None
        assert assets.asset_kind("assets:../x") is None

    def test_a_user_source_wins_over_a_built_in_one_of_the_same_name(self, catalog):
        mine = _web_ui_source(catalog["user"] / "assets", "aws",
                              [{"name": "lambda", "file": "lambda.svg"}, {"name": "extra", "file": "extra.svg"}],
                              files=["lambda.svg", "extra.svg"])
        assert assets.resolve_asset_path("assets:aws/lambda") == mine / "lambda.svg"
        assert assets.asset_kind("assets:aws/lambda") == "user"
        assert assets.resolve_asset_path("assets:aws/extra") == mine / "extra.svg"
        assert assets.asset_kind("assets:aws/extra") == "user"
        # A key only the built-in source has is found there.
        assert assets.resolve_asset_path("assets:aws/s3") == catalog["builtin"] / "aws" / "s3.svg"
        assert assets.asset_kind("assets:aws/s3") == "builtin"
        # A name without a source never takes the user's entry.
        assert assets.resolve_asset_path("icons:lambda") == catalog["builtin"] / "aws" / "lambda.svg"
        assert assets.asset_kind("icons:lambda") == "builtin"

    def test_recolor_protection_is_per_source(self, catalog):
        _web_ui_source(catalog["user"] / "assets", "brand", [{"name": "logo_light", "file": "logo_light.svg"}],
                       files=["logo_light.svg"])
        assert assets.is_recolor_protected("assets:aws/logo_light") is False
        assert assets.is_recolor_protected("assets:brand/logo_light") is True
        # A name without a source never reaches the user's asset.
        assert assets.is_recolor_protected("icons:logo_light") is False

    def test_catalog_installed(self, catalog, monkeypatch):
        monkeypatch.setattr(assets, "ASSETS_DIR", catalog["tmp"] / "none")
        assets.invalidate_manifest_cache()
        assert (assets.assets_installed(), assets.catalog_installed()) == (False, False)
        _web_ui_source(catalog["user"] / "assets", "brand", [{"name": "logo", "file": "logo.svg"}])
        assets.invalidate_manifest_cache()
        assert (assets.assets_installed(), assets.catalog_installed()) == (True, False)
        _manifest(catalog["user"] / "assets" / "hand", [{"name": "H", "file": "h.svg"}])
        assets.invalidate_manifest_cache()
        assert assets.catalog_installed() is True


def _org_sources(folder: Path, fingerprint=("test",)):
    """A stand-in for ``assets._local_org_sources``: every source folder under ``folder``."""
    def sources():
        return fingerprint, [
            (d.name, d, parse_manifest(json.loads((d / "manifest.json").read_text()), default_source=d.name))
            for d in sorted(folder.iterdir()) if (d / "manifest.json").exists()
        ]
    return sources


class TestOrgLayer:
    """The organisation's sources (kind ``org``): read from a build scope's ``org_dir``."""

    @pytest.fixture
    def layout(self, catalog):
        root = catalog["tmp"] / "build"
        builtin = root / "assets"
        _v2(builtin / "aws", "aws", {"lambda": {"file": "lambda.svg"}, "s3": {"file": "s3.svg"}})
        _v2(builtin / "material", "material", {"person": {"file": "person.svg"}})
        _v2(root / "icons", "icons", {"old": {"file": "old.svg"}})
        org = root / "org-assets"
        _v2(org / "acme", "acme", {k: {"file": f"{k}.svg"} for k in ("logo", "mark", "old", "s3")},
            recolor=False, description="Acme brand")
        _v2(org / "aws", "aws", {"lambda": {"file": "lambda.svg"}, "only-org": {"file": "only-org.svg"}})
        user = root / "user-assets"
        _web_ui_source(user, "acme", [{"name": "logo", "file": "logo.svg"}], files=["logo.svg"])
        return {"builtin": builtin, "legacy": root / "icons", "org": org, "user": user}

    def _scope(self, layout, org_dir="default"):
        return assets.assets_dir_scope(layout["builtin"], user_dir=layout["user"],
                                       org_dir=layout["org"] if org_dir == "default" else org_dir)

    def test_load_and_search_order(self, layout):
        with self._scope(layout):
            firsts = list(dict.fromkeys((m["_source"], m["_kind"]) for m in assets._load_manifests()))
            assert firsts == [("aws", "builtin"), ("material", "builtin"), ("icons-legacy", "builtin"),
                              ("acme", "org"), ("aws", "org"), ("acme", "user")]
            assert assets._search_dirs() == [
                (layout["builtin"] / "aws", "builtin"), (layout["builtin"] / "material", "builtin"),
                (layout["legacy"], "builtin"), (layout["org"] / "acme", "org"), (layout["org"] / "aws", "org"),
                (layout["user"] / "acme", "user")]
            assert assets.source_descriptions()["acme"] == "Acme brand"

    def test_a_reference_with_a_source_takes_the_highest_layer(self, layout):
        org, user, builtin = layout["org"], layout["user"], layout["builtin"]
        with self._scope(layout):
            for ref, path, kind in (
                ("assets:acme/logo", user / "acme" / "logo.svg", "user"),
                ("assets:acme/mark", org / "acme" / "mark.svg", "org"),
                ("assets:aws/lambda", org / "aws" / "lambda.svg", "org"),
                ("assets:aws/s3", builtin / "aws" / "s3.svg", "builtin"),
                ("assets:aws/only-org", org / "aws" / "only-org.svg", "org"),
            ):
                assert (assets.resolve_asset_path(ref), assets.asset_kind(ref)) == (path, kind), ref

    def test_a_name_without_a_source_takes_the_first_in_load_order(self, layout):
        with self._scope(layout):
            for ref in ("s3", "icons:s3"):
                assert assets.resolve_asset_path(ref) == layout["builtin"] / "aws" / "s3.svg"
                assert assets.asset_kind(ref) == "builtin"
            assert assets.resolve_asset_path("old") == layout["legacy"] / "old.svg"
            assert assets.resolve_asset_path("mark") == layout["org"] / "acme" / "mark.svg"
            assert assets.asset_kind("mark") == "org"

    def test_recolor_follows_the_org_manifest(self, layout):
        with self._scope(layout):
            assert assets.asset_kind("assets:acme/mark") == "org"
            assert assets.is_recolor_protected("assets:acme/mark") is True  # acme says recolor: false
            assert assets.is_recolor_protected("assets:aws/only-org") is False

    def test_a_scope_without_org_dir_reads_no_org_source(self, layout, monkeypatch):
        monkeypatch.setattr(assets, "_org_assets_dir", lambda: layout["org"])
        with self._scope(layout, org_dir=None):
            entries = assets._load_manifests()
            assert all(m["_kind"] != "org" for m in entries)
            assert all(kind != "org" for _, kind in assets._search_dirs())
            assert "acme" not in assets.source_descriptions()

    def test_outside_a_scope_there_is_no_org_source(self, layout, catalog):
        assets.invalidate_manifest_cache()
        assert assets._org_assets_dir() is None
        assert all(m["_kind"] != "org" for m in assets._load_manifests())

    def test_outside_a_scope_org_comes_before_hand_placed_sources(self, layout, catalog, monkeypatch):
        monkeypatch.setattr(assets, "_local_org_sources", _org_sources(layout["org"]))
        hand = catalog["user"] / "assets" / "hand"
        _manifest(hand, [{"name": "mark", "file": "mark.svg", "tags": ["brand"]}])
        (hand / "mark.svg").write_text("<svg/>")
        assets.invalidate_manifest_cache()
        assert assets.resolve_asset_path("mark") == layout["org"] / "acme" / "mark.svg"
        assert assets.asset_kind("mark") == "org"
        matches = _search("mark")[0]["matches"]
        assert {"ref": "assets:acme/mark", "owner": "org"} in [
            {k: m[k] for k in ("ref", "owner")} for m in matches]
        assert {m["owner"] for m in matches if m["ref"].startswith("assets:acme/")} == {"org"}

    def test_the_layer_does_not_order_search_results(self, layout, catalog, monkeypatch):
        """The same entries give the same order whether they are org or built-in (§15.0)."""
        org = catalog["tmp"] / "org-only"
        _v2(org / "brand", "brand", {
            "logo-wide": {"file": "logo-wide.svg", "tags": ["logo"]},
            "logo": {"file": "logo.svg", "tags": ["logo"]},
        })
        _v2(catalog["builtin"] / "zeta", "zeta", {"logo-mark": {"file": "logo-mark.svg", "tags": ["logo"]}})
        monkeypatch.setattr(assets, "_local_org_sources", _org_sources(org))
        assets.invalidate_manifest_cache()
        with_org = _refs(_search("logo")[0])
        assert {"assets:brand/logo", "assets:zeta/logo-mark"} <= set(with_org)

        monkeypatch.setattr(assets, "_local_org_sources", lambda: (None, []))
        (org / "brand").rename(catalog["builtin"] / "brand")
        assets.invalidate_manifest_cache()
        assert _refs(_search("logo")[0]) == with_org


# ---------------------------------------------------------------------------
# Manifest shapes and unreadable manifests
# ---------------------------------------------------------------------------

class TestBuiltinOrder:
    """A built-in source added later (``rules.late_rank``) comes after every other source."""

    @pytest.fixture
    def three(self, catalog):
        builtin = catalog["builtin"]
        _v2(builtin / "lucide", "lucide", {"camera": {"file": "camera.svg"}, "feather": {"file": "feather.svg"}})
        _v2(builtin / "material", "material", {"camera": {"file": "camera.svg"}, "person": {"file": "person.svg"}},
            recolor=False)
        _v2(builtin / "acme", "acme", {"logo": {"file": "logo.svg"}})
        assets.invalidate_manifest_cache()
        return builtin

    def test_load_and_search_order(self, three):
        firsts = list(dict.fromkeys(m["_source"] for m in assets._load_manifests()))
        assert firsts == ["acme", "aws", "material", "lucide"]
        assert [d.name for d, _ in assets._search_dirs()] == ["acme", "aws", "material", "lucide"]

    @pytest.mark.parametrize("ref", ["icons:camera", "assets:camera", "camera"])
    def test_a_name_both_have_resolves_to_the_earlier_built_in(self, three, ref):
        assert assets.resolve_asset_path(ref) == three / "material" / "camera.svg"
        if ":" in ref:  # a bare name is never recolor-protected
            assert assets.is_recolor_protected(ref) is True  # material's manifest says recolor: false
        assert assets.asset_kind(ref) == "builtin"
        assert assets.resolve_asset_path("assets:lucide/camera") == three / "lucide" / "camera.svg"
        assert assets.resolve_asset_path("feather") == three / "lucide" / "feather.svg"

    def test_the_same_inside_a_build_scope(self, three):
        with assets.assets_dir_scope(three):
            firsts = list(dict.fromkeys(m["_source"] for m in assets._load_manifests()))
            assert firsts == ["acme", "aws", "material", "lucide"]
            assert assets.resolve_asset_path("icons:camera") == three / "material" / "camera.svg"


class TestManifests:
    def test_list_shaped_manifest_is_read_and_names_filled(self, catalog):
        listed = catalog["builtin"] / "listed"
        listed.mkdir()
        (listed / "manifest.json").write_text(json.dumps([{"file": "sub/pic.png"}, {"name": "B", "file": "b.svg"}]))
        (listed / "sub").mkdir()
        (listed / "sub" / "pic.png").write_bytes(b"png")
        entries = [m for m in assets._load_manifests() if m["_source"] == "listed"]
        assert [(m["label"], m["_kind"]) for m in entries] == [("pic", "builtin"), ("B", "builtin")]
        assert assets.resolve_asset_path("assets:listed/sub/pic") == listed / "sub" / "pic.png"

    def test_broken_manifest_skips_only_that_source(self, catalog, capsys):
        broken = catalog["builtin"] / "broken"
        broken.mkdir()
        (broken / "manifest.json").write_text("{not json")
        user_broken = catalog["user"] / "assets" / "ubroken"
        user_broken.mkdir(parents=True)
        (user_broken / "manifest.json").write_bytes(b"\xff\xfe")
        (user_broken / "loose.svg").write_text("<svg/>")
        sources = {m["_source"] for m in assets._load_manifests()}
        assert sources == {"aws", "material"}
        err = capsys.readouterr().err
        assert f"WARNING: skipping asset manifest {broken / 'manifest.json'}: JSONDecodeError" in err
        assert "UnicodeDecodeError" in err
        assert assets.source_descriptions()["aws"] == "AWS icons"
        # A source whose manifest cannot be read is not searched by bare name either.
        with pytest.raises(FileNotFoundError):
            assets.resolve_asset_path("loose")
        assert {r["source"] for r in assets.list_sources()} == {"aws", "material"}

    def test_unreadable_format_and_bad_items_warn(self, catalog, capsys):
        newer = catalog["builtin"] / "newer"
        newer.mkdir()
        (newer / "manifest.json").write_text(json.dumps({"format": "sdpm-assets/3", "assets": {}}))
        partly = catalog["builtin"] / "partly"
        partly.mkdir()
        (partly / "manifest.json").write_text(json.dumps({"format": "sdpm-assets/2", "assets": {
            "ok": {"file": "ok.svg"}, "bad:key": {"file": "b.svg"}, "x": {"file": "x.svg", "kind": "logos"}}}))
        entries = [m for m in assets._load_manifests() if m["_source"] in ("newer", "partly")]
        assert [(m["_key"], m.get("kind")) for m in entries] == [("ok", None), ("x", None)]
        err = capsys.readouterr().err
        assert (f"WARNING: asset manifest {newer / 'manifest.json'}: "
                'unsupported asset manifest format "sdpm-assets/3"; update sdpm') in err
        assert f"WARNING: asset manifest {partly / 'manifest.json'}: skipped 1 item, dropped 1 value" in err

    def test_vanished_manifest_is_skipped_with_a_warning(self, catalog, capsys):
        out: list[dict] = []
        assets._load_manifest_file(catalog["tmp"] / "gone" / "manifest.json", None, out)
        assert out == []
        assert "FileNotFoundError" in capsys.readouterr().err

    def test_manifest_removed_after_listing(self, catalog, monkeypatch, capsys):
        """The Web UI removes a source's last manifest between glob() and open()."""
        brand = _web_ui_source(catalog["user"] / "assets", "brand", [{"name": "logo", "file": "logo.svg"}])
        real_glob = Path.glob

        def glob_then_remove(self, pattern):
            found = list(real_glob(self, pattern))
            if self == catalog["user"] / "assets":
                (brand / "manifest.json").unlink()
            return iter(found)

        monkeypatch.setattr(Path, "glob", glob_then_remove)
        assert {m["_source"] for m in assets._load_manifests()} == {"aws", "material"}
        assert "FileNotFoundError" in capsys.readouterr().err


# ---------------------------------------------------------------------------
# Disabled sources and the pure search functions
# ---------------------------------------------------------------------------

class TestDisabledAndSearch:
    def test_disabled_source_leaves_search_and_list_but_still_resolves(self, catalog):
        catalog["disabled"].append("material")
        assert _search("person")[0]["matches"] == []
        with pytest.raises(ValueError, match="source_filter 'material'"):
            _search("person", source_filter="material")
        assert {s["source"] for s in assets.list_sources()} == {"aws"}
        assert assets.resolve_asset_path("assets:material/person") == catalog["builtin"] / "material" / "person.svg"
        assert assets.resolve_asset_path("person") == catalog["builtin"] / "material" / "person.svg"
        # An explicit list overrides state.json.
        assert _refs(_search("person", disabled_sources=[])[0]) == ["assets:material/person"]
        assert {s["source"] for s in assets.list_sources(disabled_sources=["aws"])} == {"material"}

    def test_search_response_shapes(self, catalog):
        entries = assets._load_manifests()
        descriptions = assets.source_descriptions()
        listing = assets.search_response(entries, descriptions, [])
        assert [(r["source"], r["owner"], r["count"], r.get("description")) for r in listing["sources"]] == [
            ("aws", "builtin", 6, "AWS icons"), ("material", "builtin", 1, None)]
        assert set(listing) == {"sources"}
        found = assets.search_response(entries, descriptions, ["lambda"], limit=1)
        assert set(found) == {"results"}
        assert found["results"][0]["query"] == "lambda" and found["results"][0]["total"] == 2
        assert [m["ref"] for m in found["results"][0]["matches"]] == ["assets:aws/lambda"]
        assert set(found["results"][0]["matches"][0]) == {
            "ref", "owner", "label", "type", "description", "tags"}
        assert assets.search_response(entries, descriptions, ["  "], disabled_sources=["aws"]) == {
            "sources": [{"source": "material", "owner": "builtin", "count": 1, "tags": ["user"]}]}

    def test_all_disabled(self, catalog):
        entries = assets._load_manifests()
        everything = ["aws", "material"]
        assert assets.search_response(entries, {}, [], disabled_sources=everything) == {
            "sources": [], "all_disabled": True}
        found = assets.search_response(entries, {}, ["lambda", "x"], disabled_sources=everything)
        assert found["all_disabled"] is True
        assert [(r["query"], r["total"]) for r in found["results"]] == [("lambda", 0), ("x", 0)]
        assert "all_disabled" not in assets.search_response(entries, {}, [], disabled_sources=["aws"])
        assert "all_disabled" not in assets.search_response([], {}, [])

    def test_every_owner_matches_description_not_source(self, catalog):
        _web_ui_source(catalog["user"] / "assets", "acme-corp", [
            {"name": "logo", "file": "logo.svg", "tags": [], "description": "Primary wordmark"},
        ])
        assert _refs(_search("logo", kind_filter="logo")[0])[0] == "assets:acme-corp/logo"
        assert _refs(_search("wordmark")[0]) == ["assets:acme-corp/logo"]
        assert _refs(_search("acmecorp")[0]) == []
        assert _refs(_search("run")[0]) == ["assets:aws/lambda"]
        [match] = _search("wordmark")[0]["matches"]
        assert match == {"ref": "assets:acme-corp/logo", "owner": "user", "description": "Primary wordmark"}

    def test_summarize_sources(self):
        entries = [{"_source": "b", "file": "x.svg"}, {"_source": "a", "file": "y.svg"},
                   {"_source": "b", "file": "z.svg"}]
        assert assets.summarize_sources(entries, {"b": "Bee"}, disabled_sources={"a"}) == [
            {"source": "b", "count": 2, "description": "Bee"}]

    def test_tag_summary(self):
        def entry(tags, created=None):
            return {"tags": tags, **({"attrs": {"sdpm": {"createdAt": created}}} if created else {})}

        entries = [
            entry(["brand", "Logo"], "2026-12-01T00:00:00Z"),
            entry(["brand", "brand"], "2026-12-03T00:00:00Z"),
            entry(["logo"], "2026-12-02T00:00:00Z"),
            entry(["Logo"]),
            entry(["zeta"], "2026-12-02T00:00:00Z"),
        ]
        assert assets.tag_summary(entries) == [
            {"tag": "brand", "count": 2, "lastUsed": "2026-12-03T00:00:00Z"},
            {"tag": "Logo", "count": 2, "lastUsed": "2026-12-01T00:00:00Z"},
            {"tag": "logo", "count": 1, "lastUsed": "2026-12-02T00:00:00Z"},
            {"tag": "zeta", "count": 1, "lastUsed": "2026-12-02T00:00:00Z"},
        ]
        assert assets.tag_summary([entry(["a"])]) == [{"tag": "a", "count": 1, "lastUsed": ""}]
        assert assets.tag_summary([]) == []

    def test_source_overview(self):
        entries = [
            {"_source": "aws", "_kind": "builtin", "file": "a.svg"},
            {"_source": "aws", "_kind": "user", "file": "b.svg"},
            {"_source": "aws", "_kind": "user", "file": "c.svg"},
            {"_source": "brand", "_kind": "user", "file": "d.svg"},
            {"_source": "corp", "_kind": "external", "file": "e.svg"},
        ]
        rows = assets.source_overview(entries, {"aws": "AWS"}, disabled_sources=["brand"])
        assert rows == [
            {"source": "aws", "kind": "builtin", "count": 1, "description": "AWS", "enabled": True,
             "editable": False, "conflict": False, "shadowedBy": "user"},
            {"source": "aws", "kind": "user", "count": 2, "description": "AWS", "enabled": True,
             "editable": True, "conflict": True},
            {"source": "brand", "kind": "user", "count": 1, "description": "", "enabled": False,
             "editable": True, "conflict": False},
            {"source": "corp", "kind": "external", "count": 1, "description": "", "enabled": True,
             "editable": False, "conflict": False},
        ]

    @pytest.mark.parametrize("present, expected", [
        # builtin + org: the built-in row loses to the organisation's.
        (("builtin", "org"), {"builtin": ("org", False), "org": (None, False)}),
        # user + builtin: the built-in row loses, the user row is a conflict.
        (("builtin", "user"), {"builtin": ("user", False), "user": (None, True)}),
        # user + org: the organisation row loses, the user row is a conflict.
        (("org", "user"), {"org": ("user", False), "user": (None, True)}),
        # user + external rank the same: nothing loses.
        (("external", "user"), {"external": (None, False), "user": (None, False)}),
        # every layer: the user wins over all.
        (("builtin", "external", "org", "user"), {"builtin": ("user", False), "external": (None, False),
                                                 "org": ("user", False), "user": (None, True)}),
    ])
    def test_source_overview_marks_the_shadowed_layer(self, present, expected):
        entries = [{"_source": "acme", "_kind": kind, "file": "a.svg"} for kind in present]
        rows = assets.source_overview(entries, {})
        assert {r["kind"]: (r.get("shadowedBy"), r["conflict"]) for r in rows} == expected

    def test_source_overview_names_the_layer_that_shadows_a_row(self):
        def row(source, kind):
            return {"_source": source, "_kind": kind, "file": "x.svg"}

        entries = [row("acme", "org"), row("acme", "user"), row("aws", "builtin"), row("aws", "org"),
                   row("corp", "external"), row("corp", "user"), row("corp", "org"), row("hand", "external"),
                   row("hand", "builtin")]
        rows = {(r["source"], r["kind"]): r for r in assets.source_overview(entries, {})}
        assert {key: r.get("shadowedBy") for key, r in rows.items()} == {
            ("acme", "org"): "user", ("acme", "user"): None, ("aws", "builtin"): "org", ("aws", "org"): None,
            ("corp", "external"): None, ("corp", "org"): "user", ("corp", "user"): None,
            ("hand", "builtin"): "external", ("hand", "external"): None,
        }
        assert {key for key, r in rows.items() if r["conflict"]} == {("acme", "user"), ("corp", "user")}

    def test_entry_for_ref(self, catalog):
        entries = assets._load_manifests()
        assert assets.entry_for_ref(entries, "assets:aws/res/lambda-fn")["label"] == "Lambda Function"
        assert assets.entry_for_ref(entries, "assets:material/lambda") is None
        assert assets.entry_for_ref(entries, "icons:lambda") is None
        assert assets.entry_for_ref(entries, "assets:lambda") is None


# ---------------------------------------------------------------------------
# assets_dir_scope with user_dir
# ---------------------------------------------------------------------------

class TestScope:
    def test_scope_reads_only_its_directories(self, catalog):
        # Process-wide sources that a scope must not see.
        corp = _manifest(catalog["tmp"] / "corp", [{"name": "C", "file": "c.svg"}], source="corp")
        catalog["extra"].append({"manifest": str(corp)})
        _manifest(catalog["user"] / "assets" / "hand", [{"name": "H", "file": "h.svg"}])

        build = catalog["tmp"] / "build"
        _manifest(build / "assets" / "aws", [{"name": "Icon", "file": "Icon.svg", "type": "service"}],
                  source="aws")
        (build / "assets" / "aws" / "Icon.svg").write_text("<svg/>")
        user_dir = build / "user-assets"
        _manifest(user_dir / "my-company", [{"name": "logo", "file": "logo.svg"}], source="my-company")
        (user_dir / "my-company" / "logo.svg").write_text("<svg/>")
        (user_dir / "my-company" / "loose.svg").write_text("<svg/>")

        with assets.assets_dir_scope(build / "assets", user_dir=user_dir):
            entries = assets._load_manifests()
            assert [(m["_source"], m["_kind"], m["_recolor_protected"]) for m in entries] == [
                ("aws", "builtin", False), ("my-company", "user", True)]
            assert assets.resolve_asset_path("assets:my-company/logo") == user_dir / "my-company" / "logo.svg"
            assert assets.asset_kind("assets:my-company/logo") == "user"
            assert assets.is_recolor_protected("assets:my-company/logo") is True
            with pytest.raises(FileNotFoundError):
                assets.resolve_asset_path("logo")
            with pytest.raises(FileNotFoundError):
                assets.resolve_asset_path("loose")
            with pytest.raises(FileNotFoundError):
                assets.resolve_asset_path("c")
            assert set(assets.source_descriptions()) <= {"aws", "my-company"}

        with assets.assets_dir_scope(build / "assets"):
            assert {m["_source"] for m in assets._load_manifests()} == {"aws"}
        # Inside a scope a built-in source is its directory name, whatever the manifest says.
        _manifest(build / "assets" / "corp-icons", [{"file": "c.svg"}], source="corp",
                  recolorProtected=True, description="Corp")
        (build / "assets" / "corp-icons" / "c.svg").write_text("<svg/>")
        with assets.assets_dir_scope(build / "assets", user_dir=user_dir):
            assert assets.resolve_asset_path("assets:corp-icons/c") == build / "assets" / "corp-icons" / "c.svg"
            assert assets.is_recolor_protected("assets:corp-icons/c") is True
            assert assets.source_descriptions()["corp-icons"] == "Corp"
        # Outside the scope the process catalog is back.
        assert {m["_source"] for m in assets._load_manifests()} == {"corp", "aws", "material", "hand"}


# ---------------------------------------------------------------------------
# AssetView
# ---------------------------------------------------------------------------

class TestViews:
    def test_plain_number(self):
        from decimal import Decimal

        from sdpm.knowledge.assets.views import plain_number

        assert plain_number(Decimal("3.2")) == 3.2 and isinstance(plain_number(Decimal("3.2")), float)
        assert plain_number(Decimal("320")) == 320 and isinstance(plain_number(Decimal("320")), int)
        assert plain_number(Decimal("320.0")) == 320 and isinstance(plain_number(Decimal("320.0")), int)
        assert plain_number(2.0) == 2 and isinstance(plain_number(2.0), int)
        assert plain_number(7) == 7 and plain_number(0.5) == 0.5
        for value in (None, True, False, "3", float("nan"), Decimal("Infinity"), [1]):
            assert plain_number(value) is None

    def test_user_asset_view(self):
        from decimal import Decimal

        from sdpm.knowledge.assets.manifest import ParsedManifest, build_entries
        from sdpm.knowledge.assets.views import asset_view

        item = {
            "file": "logo.svg", "tags": ["a"], "description": "d", "kind": "logo", "background": "light",
            "aspectRatio": 3.2,
            "attrs": {"sdpm": {
                "format": "svg", "width": Decimal("320"), "height": Decimal("100"), "bytes": Decimal("18234"),
                "sanitized": {"changed": False, "visual": False, "removed": []}, "uploadId": "3f" * 16,
                "createdAt": "t1", "updatedAt": "t2",
            }},
        }
        parsed = ParsedManifest(version=2, source="my-company", description=None, license=None, managed_by="sdpm",
                                kind=None, recolor=False, items={"logo": item}, problems=[])
        [entry] = build_entries(parsed, files_dir=None, source_kind="user", force_protected=True)
        entry["s3Key"] = "user-assets/u/my-company/x.svg"
        view = asset_view(entry, url="https://x")
        assert view == {
            "source": "my-company", "key": "logo", "label": "logo", "aliases": [], "ref": "assets:my-company/logo",
            "sourceKind": "user", "kind": "logo", "background": "light",
            "file": "logo.svg", "format": "svg", "tags": ["a"], "description": "d", "width": 320,
            "height": 100, "aspectRatio": 3.2, "bytes": 18234,
            "sanitized": {"changed": False, "visual": False, "removed": []},
            "createdAt": "t1", "updatedAt": "t2", "editable": True, "url": "https://x",
        }
        assert list(view)[:8] == ["source", "key", "label", "aliases", "ref", "sourceKind", "kind", "background"]
        assert json.loads(json.dumps(view)) == view  # plain JSON, no Decimal

    def test_builtin_asset_view(self, catalog):
        from sdpm.knowledge.assets.views import asset_view

        entry = assets.entry_for_ref(assets._load_manifests(), "assets:aws/s3")
        view = asset_view(entry, url="/u")
        assert view == {
            "source": "aws", "key": "s3", "label": "Amazon S3", "aliases": ["Amazon S3"], "ref": "assets:aws/s3",
            "sourceKind": "builtin",
            "file": "s3.svg", "format": "svg", "tags": ["object storage"], "description": "", "aspectRatio": 2,
            "editable": False, "url": "/u",
        }

    def test_view_of_a_key_other_than_the_file_name(self, catalog):
        from sdpm.knowledge.assets.views import asset_view

        _v2(catalog["builtin"] / "brand", "brand", {"logo": {"file": "files/x1.png", "aliases": ["Logo"]}})
        entry = assets.entry_for_ref(assets._load_manifests(), "assets:brand/logo")
        view = asset_view(entry, url="/u")
        assert (view["key"], view["label"], view["aliases"], view["ref"], view["format"]) == (
            "logo", "Logo", ["Logo"], "assets:brand/logo", "png")


# ---------------------------------------------------------------------------
# The organisation pack on this machine (outside a build scope)
# ---------------------------------------------------------------------------

_HIDING = "format: 1\nhide:\n  assetSources: [material]\n  assets: [aws/arrow]\n"


class TestLocalOrgPack:
    """Outside a build scope the organisation's sources are the installed pack's checked ones."""

    @pytest.fixture(autouse=True)
    def fresh(self, monkeypatch, catalog):
        monkeypatch.setattr(local, "_cache", None)
        monkeypatch.setattr(local, "_warned", None)
        monkeypatch.setattr(local, "builtin_names", lambda: _BUILTIN)
        monkeypatch.setattr(assets, "_manifest_cache_org", None)
        config.invalidate_cache()
        yield
        config.invalidate_cache()

    def _install(self, tmp_path, name="pack.zip", changes=None):
        src = tmp_path / f"src-{name}"
        _pack(src, {"policy.yaml": _HIDING, **(changes or {})})
        return local.install(_zip(src, tmp_path / name), _BUILTIN)

    def test_an_installed_pack_resolves_and_is_searched_as_org(self, catalog, tmp_path):
        self._install(tmp_path)
        org = config.get_user_config_dir() / "org" / "assets" / "acme"
        assert assets.resolve_asset_path("assets:acme/logo") == org / "logo.svg"
        assert assets.asset_kind("assets:acme/logo") == "org"
        assert assets.asset_kind("logo") == "org"
        matches = _search("logo")[0]["matches"]
        assert (matches[0]["ref"], matches[0]["owner"]) == ("assets:acme/logo", "org")
        assert assets.source_descriptions().get("acme") is None  # the pack's manifest has none
        assert [r["source"] for r in assets.list_sources()] == ["acme", "aws"]

    def test_what_the_policy_hides_leaves_search_and_still_resolves(self, catalog, tmp_path):
        self._install(tmp_path)
        assert _search("person")[0]["total"] == 0
        assert "assets:aws/arrow" not in _refs(_search("arrow")[0])
        assert [r["source"] for r in assets.search_assets([])["sources"]] == ["acme", "aws"]
        with pytest.raises(ValueError, match="source_filter"):
            assets.search_assets([], source_filter="material")
        assert assets.resolve_asset_path("assets:material/person") == catalog["builtin"] / "material" / "person.svg"
        assert assets.resolve_asset_path("assets:aws/arrow") == catalog["builtin"] / "aws" / "arrow.svg"

    def test_a_new_pack_is_used_without_invalidating_the_cache(self, catalog, tmp_path):
        self._install(tmp_path)
        assert _refs(_search("mark")[0]) == []
        manifest = json.dumps({"format": "sdpm-assets/2", "assets": {
            "logo": {"file": "logo.svg"}, "photo": {"file": "photo.png"}, "mark": {"file": "logo.svg"}}})
        self._install(tmp_path, "v2.zip", {
            "pack.yaml": 'format: 1\nname: Acme\nversion: "2026.12.2"\n', "assets/acme/manifest.json": manifest})
        assert _refs(_search("mark")[0]) == ["assets:acme/mark"]

    def test_an_svg_the_folder_checks_leave_out_does_not_resolve(self, catalog, tmp_path):
        folder = _pack(tmp_path / "kept", {"policy.yaml": _HIDING, "assets/acme/logo.svg": _changed_svg()})
        home = config.get_user_config_dir()
        home.mkdir(parents=True, exist_ok=True)
        (home / "config.json").write_text(json.dumps({"org_dir": str(folder)}), encoding="utf-8")
        config.invalidate_cache()
        assert local.local_state().mode == "folder"
        assert assets.asset_kind("assets:acme/photo") == "org"
        for ref in ("assets:acme/logo", "logo"):
            with pytest.raises(FileNotFoundError):
                assets.resolve_asset_path(ref)
