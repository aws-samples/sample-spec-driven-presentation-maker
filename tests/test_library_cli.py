# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""sdpm.library_cli: the JSON process the Local Web UI spawns for styles, templates and the pack."""

import io
import json
import os
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

from sdpm import config, library_cli
from sdpm.knowledge.orgpack import local
from test_orgpack_build import _zip
from test_orgpack_check import _TEMPLATES, _pack

REPO = Path(__file__).resolve().parents[1]
BOOT = "import sys; sys.path.insert(0, sys.argv[1]); from sdpm.library_cli import main; main()"
_POLICY = ("format: 1\nhide:\n  styles: [racing]\n  templates: [blank-dark]\n"
           "defaultStyle: acme-standard\ndefaultTemplate: acme-16x9\ndefaultTheme: acme\n")


@pytest.fixture(autouse=True)
def _fresh(monkeypatch):
    monkeypatch.setattr(local, "_cache", None)
    monkeypatch.setattr(local, "_warned", None)
    monkeypatch.delenv("SDPM_STYLES_DIR", raising=False)
    monkeypatch.delenv("SDPM_TEMPLATES_DIR", raising=False)
    config.invalidate_cache()
    yield
    config.invalidate_cache()


def _home() -> Path:
    return config.get_user_config_dir()


def _pack_zip(tmp_path: Path, name: str = "org.zip", changes: dict | None = None) -> Path:
    """A pack checked against the real bundled names: it hides racing and blank-dark."""
    src = _pack(tmp_path / f"src-{name}", {"policy.yaml": _POLICY, **(changes or {})})
    return _zip(src, tmp_path / name)


@pytest.fixture
def org(tmp_path) -> Path:
    local.install(_pack_zip(tmp_path))
    return _home() / "org"


def _state(**values) -> None:
    _home().mkdir(parents=True, exist_ok=True)
    (_home() / "state.json").write_text(json.dumps(values), encoding="utf-8")


def _ask(request: dict):
    return library_cli.handle(request)


def _refused(request: dict) -> library_cli.Refused:
    with pytest.raises(library_cli.Refused) as caught:
        library_cli.handle(request)
    return caught.value


@pytest.fixture
def analysed(monkeypatch) -> list[str]:
    """analyze_template stood in for: the names it was called with; ``broken.pptx`` fails."""
    from sdpm.engine import analyzer

    calls = []

    def fake(path):
        calls.append(Path(path).name)
        if Path(path).name == "broken.pptx":
            raise ValueError("not a pptx")
        return {"theme_colors": {"accent1": "#123456"}, "fonts": {"major": "Inter"}, "layouts": [{}, {}]}

    monkeypatch.setattr(analyzer, "analyze_template", fake)
    return calls


# --- styles -------------------------------------------------------------------------------

def test_styles_apply_the_policy_mark_the_users_hidden_ones_and_carry_the_html(org):
    _state(hidden_builtins={"styles": ["typographic"]})
    styles = _ask({"op": "styles"})["styles"]
    first = styles[0]
    assert (first["name"], first["kind"], first["default"], first["hidden"]) == ("acme-standard", "org", True, False)
    assert "<title>Acme standard</title>" in first["html"]
    by_name = {s["name"]: s for s in styles}
    assert "racing" not in by_name
    assert by_name["typographic"]["hidden"] is True and by_name["typographic"]["html"]
    assert all("path" not in s for s in styles)


def test_a_users_style_shadows_the_one_of_its_name(org):
    (_home() / "styles").mkdir()
    (_home() / "styles" / "acme-standard.html").write_text("<html><title>mine</title></html>", encoding="utf-8")
    row = next(s for s in _ask({"op": "styles"})["styles"] if s["name"] == "acme-standard")
    assert row["kind"] == "user" and row["shadows"] == ["org"] and "mine" in row["html"]


# --- templates ----------------------------------------------------------------------------

def test_templates_are_analysed_once_and_the_updates_returned(org, analysed):
    (_home() / "templates").mkdir()
    (_home() / "templates" / "mine.pptx").write_bytes((_TEMPLATES / "blank-light.pptx").read_bytes())
    _state(template_metadata={"builtin:blank-light": {"theme_colors": {"accent1": "#000000"}, "fonts": {},
                                                      "layout_count": 3}})
    answer = _ask({"op": "templates"})
    rows = {t["name"]: t for t in answer["templates"]}
    assert "blank-dark" not in rows
    assert rows["acme-16x9"]["kind"] == "org" and rows["acme-16x9"]["default"] is True
    assert rows["acme-16x9"]["description"] == "The Acme 16:9 deck."
    assert rows["acme-16x9"]["layout_count"] == 2 and rows["mine"]["theme_colors"] == {"accent1": "#123456"}
    assert rows["blank-light"]["theme_colors"] == {"accent1": "#000000"} and rows["blank-light"]["hidden"] is False
    assert sorted(analysed) == ["acme-16x9.pptx", "mine.pptx"]
    updates = answer["metadata_updates"]
    assert set(updates) == {"org:acme-16x9", "mine"}
    info = (org / "templates" / "acme-16x9.pptx").stat()
    assert updates["org:acme-16x9"]["stamp"] == f"{info.st_mtime_ns}:{info.st_size}"
    assert "stamp" not in updates["mine"]
    assert all("path" not in t for t in answer["templates"])

    _state(template_metadata={"builtin:blank-light": {"theme_colors": {}}, **updates})
    analysed.clear()
    assert _ask({"op": "templates"})["metadata_updates"] == {} and analysed == []


def test_an_organisation_template_whose_file_changed_is_analysed_again(org, analysed):
    path = org / "templates" / "acme-16x9.pptx"
    _state(template_metadata={"org:acme-16x9": {"theme_colors": {"a": "#000000"}, "stamp": "0:0", "note": "kept"}})
    updates = _ask({"op": "templates"})["metadata_updates"]
    assert "acme-16x9.pptx" in analysed
    info = path.stat()
    assert updates["org:acme-16x9"] == {"theme_colors": {"accent1": "#123456"}, "fonts": {"major": "Inter"},
                                        "layout_count": 2, "stamp": f"{info.st_mtime_ns}:{info.st_size}",
                                        "note": "kept"}


def test_a_template_that_cannot_be_analysed_lists_with_empty_fields(analysed):
    (_home() / "templates").mkdir(parents=True)
    (_home() / "templates" / "broken.pptx").write_bytes(b"not a pptx")
    _state(template_metadata={"broken": {"description": "mine"}})
    answer = _ask({"op": "templates"})
    row = next(t for t in answer["templates"] if t["name"] == "broken")
    assert (row["theme_colors"], row["fonts"], row["layout_count"]) == ({}, {}, 0)
    assert "broken" not in answer["metadata_updates"]


# --- locate, hide, reserved ---------------------------------------------------------------

def test_locate_looks_in_the_user_then_the_organisation_then_the_built_in_folder(org):
    found = _ask({"op": "locate", "type": "style", "name": "acme-standard"})
    assert found == {"kind": "org", "path": str(org / "styles" / "acme-standard.html")}
    (_home() / "styles").mkdir()
    (_home() / "styles" / "acme-standard.html").write_text("<html></html>", encoding="utf-8")
    assert _ask({"op": "locate", "type": "style", "name": "acme-standard.html"})["kind"] == "user"
    assert _ask({"op": "locate", "type": "style", "name": "racing"})["kind"] == "builtin"
    assert _ask({"op": "locate", "type": "template", "name": "acme-16x9"}) == {
        "kind": "org", "path": str(org / "templates" / "acme-16x9.pptx")}
    assert _ask({"op": "locate", "type": "template", "name": "blank-dark"})["kind"] == "builtin"


def test_locate_answers_null_for_an_unknown_or_unsafe_name_and_a_file_the_pack_left_out(org):
    assert _ask({"op": "reserved", "type": "style"}) == {"names": ["acme-standard"]}  # the pack is read
    (org / "styles" / "stray.html").write_text("<html></html>", encoding="utf-8")
    for name in ("missing", "../org/styles/acme-standard", "stray", "."):
        assert _ask({"op": "locate", "type": "style", "name": name}) is None
    assert _refused({"op": "locate", "type": "theme", "name": "x"}).code == "invalid_request"
    assert _refused({"op": "locate", "type": "style"}).code == "invalid_request"


def test_hide_returns_the_new_hidden_names(org):
    _state(hidden_builtins={"styles": ["typographic"]})
    assert _ask({"op": "hide", "type": "style", "name": "acme-standard", "hidden": True}) == {
        "hidden": ["typographic", "acme-standard"]}
    assert _ask({"op": "hide", "type": "style", "name": "typographic", "hidden": False}) == {"hidden": []}
    assert json.loads((_home() / "state.json").read_text()) == {"hidden_builtins": {"styles": ["typographic"]}}


def test_hide_refuses_a_users_item_and_the_last_visible_one(monkeypatch):
    from sdpm import api

    (_home() / "templates").mkdir(parents=True)
    (_home() / "templates" / "mine.pptx").write_bytes(b"x")
    refused = _refused({"op": "hide", "type": "template", "name": "mine", "hidden": True})
    assert (refused.code, refused.message) == ("hide_refused", "Only a built-in or organisation item can be hidden")
    monkeypatch.setattr(api, "library_templates", lambda *_a, **_k: [{"name": "a", "kind": "builtin"},
                                                                    {"name": "b", "kind": "org"}])
    _state(hidden_builtins={"templates": ["a"]})
    refused = _refused({"op": "hide", "type": "template", "name": "b", "hidden": True})
    assert (refused.code, refused.message) == ("hide_refused", "The last visible one cannot be hidden")
    assert _refused({"op": "hide", "type": "template", "name": "b", "hidden": "yes"}).code == "invalid_request"


def test_reserved_names_are_the_packs(org):
    assert _ask({"op": "reserved", "type": "style"}) == {"names": ["acme-standard"]}
    assert _ask({"op": "reserved", "type": "template"}) == {"names": ["acme-16x9"]}


def test_nothing_is_reserved_without_a_pack():
    assert _ask({"op": "reserved", "type": "style"}) == {"names": []}


# --- the organisation pack ----------------------------------------------------------------

def test_org_view_shows_the_pack_its_themes_and_where_it_is_read(org):
    view = _ask({"op": "org_view"})
    assert view["pack"] == {"name": "Acme", "version": "2026.12.1", "description": "Acme decks"}
    assert view["defaults"] == {"style": "acme-standard", "template": "acme-16x9", "theme": "acme"}
    assert [(t["id"], t["kind"]) for t in view["themes"]["items"]] == [("acme", "org")]
    assert view["local"]["mode"] == "installed" and view["local"]["location"] == str(org)
    json.dumps(view)


def test_org_view_without_a_pack():
    view = _ask({"op": "org_view"})
    assert view["pack"] is None and view["local"]["mode"] == "none"


def test_org_install_then_the_same_pack_then_remove(tmp_path):
    zip_path = _pack_zip(tmp_path)
    answer = _ask({"op": "org_install", "path": str(zip_path)})
    assert answer == {"pack": {"name": "Acme", "version": "2026.12.1"}, "same": False,
                      "counts": {"styles": 1, "templates": 1, "themes": 1, "sources": 1}, "notices": []}
    assert _ask({"op": "org_install", "path": str(zip_path)})["same"] is True
    assert _ask({"op": "org_remove"}) == {"removed": True}
    assert _refused({"op": "org_remove"}).code == "not_installed"


def test_org_install_refusals_carry_at_most_50_reasons(tmp_path, org):
    bad = tmp_path / "bad.zip"
    with zipfile.ZipFile(bad, "w") as zf:
        for i in range(60):
            zf.writestr(f"../x{i}", b"x")
    refused = _refused({"op": "org_install", "path": str(bad)})
    assert refused.code == "archive_unsafe"
    assert len(refused.reasons) == 51 and refused.reasons[-1] == "and 10 more"
    assert (org / local.MARKER).is_file()
    assert _refused({"op": "org_install", "path": str(tmp_path / "missing.zip")}).code == "invalid_request"


# --- the protocol -------------------------------------------------------------------------

def _run(request) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-c", BOOT, str(REPO / "sdpm")],
        input=request if isinstance(request, str) else json.dumps(request),
        capture_output=True, text=True, env=dict(os.environ), cwd=str(REPO), timeout=120,
    )


def test_the_process_answers_one_json_value(org):
    proc = _run({"op": "reserved", "type": "style"})
    assert proc.returncode == 0, proc.stderr
    assert json.loads(proc.stdout) == {"names": ["acme-standard"]}


@pytest.mark.parametrize("request_text", ["{", json.dumps({"op": "frobnicate"}), json.dumps([1])])
def test_a_bad_request_is_answered_with_an_error(request_text):
    proc = _run(request_text)
    assert proc.returncode == 0
    assert json.loads(proc.stdout)["error"]["code"] == "invalid_request"


def test_a_refusal_with_reasons_carries_them(tmp_path, monkeypatch, capsys):
    def refuse(_request):
        raise library_cli.Refused("pack_invalid", "nothing was installed", ["a", "b"])

    monkeypatch.setitem(library_cli._OPS, "org_install", refuse)
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps({"op": "org_install"})))
    with pytest.raises(SystemExit) as done:
        library_cli.main()
    assert done.value.code == 0
    assert json.loads(capsys.readouterr().out) == {
        "error": {"code": "pack_invalid", "message": "nothing was installed", "reasons": ["a", "b"]}}


def test_anything_else_is_a_traceback_and_exit_1(monkeypatch, capsys):
    def broken(_request):
        raise RuntimeError("boom")

    monkeypatch.setitem(library_cli._OPS, "styles", broken)
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps({"op": "styles"})))
    with pytest.raises(SystemExit) as done:
        library_cli.main()
    assert done.value.code == 1
    captured = capsys.readouterr()
    assert captured.out == "" and "RuntimeError: boom" in captured.err
