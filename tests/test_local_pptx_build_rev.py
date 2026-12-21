# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""Local PPTX builds publish in build order (sdpm.engine.publish).

Two run_python builds of one deck can overlap (parallel composers). Each test stops
one build at a fixed point with events, runs the other through, then lets the first
finish: no sleeps, so each fails the same way every time without the fix.
LibreOffice and poppler are faked (tests/fake_libreoffice.py).
"""

from __future__ import annotations

import json
import sys
import threading
import zipfile
from pathlib import Path

import pytest
from PIL import Image
from pptx import Presentation

import fake_libreoffice
import sdpm.api
import sdpm.engine.builder
import sdpm.engine.preview
from sdpm import tools
from sdpm.engine.preview.compose import source_hash
from sdpm.engine.publish import next_build_rev, publish

_local = str(Path(__file__).resolve().parent.parent / "servers" / "local")
if _local not in sys.path:
    sys.path.insert(0, _local)

import sandbox_tools  # noqa: E402  (servers/local)

_WAIT = 60  # seconds; only a broken test waits this long


def _slide(text: str) -> dict:
    return {"layout": "Title Only", "title": text,
            "elements": [{"type": "textbox", "text": text, "x": 60, "y": 160, "width": 500, "height": 80}]}


@pytest.fixture()
def deck(tmp_path: Path) -> Path:
    d = tmp_path / "deck"
    (d / "slides").mkdir(parents=True)
    (d / "specs").mkdir()
    (d / "deck.json").write_text(json.dumps({"template": "blank-dark", "defaultTextColor": "#FFFFFF"}))
    (d / "specs" / "outline.md").write_text("- [first] First\n- [alpha] Alpha\n")
    (d / "slides" / "first.json").write_text(json.dumps(_slide("FIRST-V0")))
    (d / "slides" / "alpha.json").write_text(json.dumps(_slide("ALPHA-V0")))
    return d


@pytest.fixture()
def office(monkeypatch):
    return fake_libreoffice.install(monkeypatch)


def _run(deck: Path, code: str, measure: list[str] | None = None) -> dict:
    return json.loads(sandbox_tools.run_python(purpose="t", code=code, deck_id=str(deck), measure_slides=measure))


def _write(slug: str, text: str) -> str:
    return f"write_json('slides/{slug}.json', {_slide(text)!r})"


def _texts(pptx: Path) -> set[str]:
    return {shape.text_frame.text for s in Presentation(str(pptx)).slides for shape in s.shapes if shape.has_text_frame}


def _latest_compose(deck: Path, slug: str) -> dict:
    from shared.artifact_keys import latest_compose_keys

    name = latest_compose_keys(p.name for p in (deck / "compose").iterdir())[slug]
    return json.loads((deck / "compose" / name).read_text(encoding="utf-8"))


def _in_thread(name: str, fn) -> tuple[threading.Thread, dict]:
    box: dict = {}

    def target():
        try:
            box["out"] = fn()
        except BaseException as exc:  # surfaced by the test's join
            box["exc"] = exc

    t = threading.Thread(target=target, name=name, daemon=True)
    t.start()
    return t, box


def _join(t: threading.Thread, box: dict) -> dict:
    t.join(_WAIT)
    assert not t.is_alive(), "stalled build"
    if "exc" in box:
        raise box["exc"]
    return box["out"]


def test_an_older_full_build_never_replaces_a_newer_output_pptx(deck, office, monkeypatch):
    """B reads the deck, A commits alpha and publishes, then B saves last."""
    b_read, a_done = threading.Event(), threading.Event()
    real_build = sdpm.api._build

    def gated_build(config, out):
        if threading.current_thread().name == "B" and Path(out).name == "output.pptx":
            b_read.set()
            assert a_done.wait(_WAIT)
        return real_build(config, out)

    monkeypatch.setattr(sdpm.api, "_build", gated_build)
    t, box = _in_thread("B", lambda: _run(deck, _write("first", "FIRST-V1")))
    assert b_read.wait(_WAIT)
    a = _run(deck, _write("alpha", "ALPHA-V1"))
    a_done.set()
    b = _join(t, box)

    assert "pptx" in a and "pptx" in b and "pptx_error" not in b
    assert {"FIRST-V1", "ALPHA-V1"} <= _texts(deck / "output.pptx")


def test_an_older_render_never_replaces_a_newer_compose_or_preview(deck, office, monkeypatch):
    """B renders first+alpha (alpha on page 2), A commits alpha and renders it alone
    (page 1), then B writes its compose and previews last."""
    b_rendered, a_done = threading.Event(), threading.Event()
    real_generate = sdpm.api.generate

    def gated_generate(*args, **kwargs):
        built = real_generate(*args, **kwargs)
        if threading.current_thread().name == "B" and kwargs.get("only_slugs") is not None:
            b_rendered.set()
            assert a_done.wait(_WAIT)
        return built

    monkeypatch.setattr(sdpm.api, "generate", gated_generate)
    t, box = _in_thread("B", lambda: _run(deck, _write("first", "FIRST-V1"), measure=["alpha"]))
    assert b_rendered.wait(_WAIT)
    _run(deck, _write("alpha", "ALPHA-V1"))
    a_done.set()
    _join(t, box)

    payload = json.dumps(_latest_compose(deck, "alpha"))
    assert "ALPHA-V1" in payload and "ALPHA-V0" not in payload
    with Image.open(deck / "preview" / "alpha.png") as png:
        assert png.getpixel((0, 0))[0] == 1  # the fake pdftoppm paints page n with red n: A's page 1


def test_a_compose_payload_hashes_the_slide_version_it_draws(deck, office, monkeypatch):
    """A slide write lands between the full build and the render of one call."""
    real_generate = sdpm.api.generate

    def racing_generate(*args, **kwargs):
        if kwargs.get("only_slugs") is not None:
            (deck / "slides" / "alpha.json").write_text(json.dumps(_slide("ALPHA-V1")))
        return real_generate(*args, **kwargs)

    monkeypatch.setattr(sdpm.api, "generate", racing_generate)
    _run(deck, "write_json('deck.json', {**read_json('deck.json'), 'title': 'T'})")

    payload = _latest_compose(deck, "alpha")
    drawn = "ALPHA-V1" if "ALPHA-V1" in json.dumps(payload["components"]) else "ALPHA-V0"
    assert payload["sourceHash"] == source_hash({**_slide(drawn), "id": "alpha"})


@pytest.mark.parametrize("entry", ["run_python", "generate_pptx"])
def test_a_reader_during_a_build_gets_the_whole_previous_file(deck, office, monkeypatch, entry):
    """A download while the build is half way through writing its .pptx."""
    _run(deck, _write("alpha", "ALPHA-V1"))
    seen: list[bool] = []
    real_save = sdpm.engine.builder.PPTXBuilder.save

    def half_save(self, output_path, *args, **kwargs):
        Path(output_path).write_bytes(b"PK\x03\x04 half written")
        seen.append(zipfile.is_zipfile(deck / "output.pptx"))
        return real_save(self, output_path, *args, **kwargs)

    monkeypatch.setattr(sdpm.engine.builder.PPTXBuilder, "save", half_save)
    if entry == "run_python":
        _run(deck, _write("alpha", "ALPHA-V2"))
    else:
        assert tools.generate_pptx(str(deck))["output_path"] == str(deck / "output.pptx")

    assert seen and all(seen)
    assert ("ALPHA-V2" if entry == "run_python" else "ALPHA-V1") in _texts(deck / "output.pptx")


def test_the_layout_check_reads_its_own_build(deck, office, monkeypatch):
    """Another build is half way through output.pptx while this one checks layout."""
    _run(deck, _write("alpha", "ALPHA-V1"))
    real_check = sdpm.engine.preview.check_layout_imbalance_data

    def check_while_another_build_saves(pptx_path, *args, **kwargs):
        (deck / "output.pptx").write_bytes(b"PK\x03\x04 another build, half written")
        return real_check(pptx_path, *args, **kwargs)

    monkeypatch.setattr(sdpm.engine.preview, "check_layout_imbalance_data", check_while_another_build_saves)
    out = _run(deck, _write("alpha", "ALPHA-V2"), measure=["alpha"])

    assert "pptx_error" not in out and "pptx" in out
    assert "ALPHA-V2" in _texts(deck / "output.pptx")


def test_a_stale_notes_file_removed_by_another_build_is_not_an_error(deck, office, monkeypatch):
    """speakerNotes back to "pptx": a concurrent build removes output.notes.md between
    this build's check and its delete."""
    notes = deck / "output.notes.md"
    notes.write_text("# old notes\n")
    real_is_file = Path.is_file

    def racing_is_file(self):
        found = real_is_file(self)
        if found and self == notes:
            notes.unlink()
        return found

    monkeypatch.setattr(Path, "is_file", racing_is_file)
    out = _run(deck, _write("alpha", "ALPHA-V1"))

    assert "pptx_error" not in out and "pptx" in out
    assert not notes.exists()


def test_build_revs_are_unique_and_increasing(tmp_path):
    revs: list[int] = []
    lock = threading.Lock()

    def take():
        for _ in range(20):
            rev = next_build_rev(tmp_path)
            with lock:
                revs.append(rev)

    threads = [threading.Thread(target=take) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(_WAIT)
    assert len(set(revs)) == 80
    assert next_build_rev(tmp_path) > max(revs)


def test_publish_keeps_a_newer_group(tmp_path):
    (tmp_path / "new.png").write_bytes(b"new")
    (tmp_path / "old.png").write_bytes(b"old")
    assert publish(tmp_path, 2, {"preview/a": {"preview/a.png": tmp_path / "new.png"}}) == {"preview/a"}
    assert publish(tmp_path, 1, {"preview/a": {"preview/a.png": tmp_path / "old.png"}}) == set()
    assert (tmp_path / "preview" / "a.png").read_bytes() == b"new"


def test_generate_pptx_refuses_a_name_before_writing(tmp_path, monkeypatch):
    root = tmp_path / "decks"
    root.mkdir()
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("SDPM_DECK_ROOT", str(root))
    with pytest.raises(ValueError, match="No deck at route53-restore: pass the output_dir returned by init_deck_workspace.") as err:
        tools.generate_pptx("route53-restore")
    assert "Decks with that name" not in str(err.value)
    assert not (tmp_path / "route53-restore").exists()


def test_generate_pptx_refusal_names_the_decks_with_that_name(tmp_path, monkeypatch):
    root = tmp_path / "decks"
    found = root / "20261220-2040-route53-restore"
    found.mkdir(parents=True)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("SDPM_DECK_ROOT", str(root))
    with pytest.raises(ValueError) as err:
        tools.generate_pptx("route53-restore")
    assert str(err.value).endswith(f"Decks with that name: {found}")
    assert not (tmp_path / "route53-restore").exists()


@pytest.mark.parametrize("entry", ["run_python", "generate_pptx"])
def test_a_deck_path_under_home_is_expanded(deck, office, monkeypatch, entry):
    # Taken the way show_deck takes it: "~/deck" is the deck in the home folder, and
    # nothing is written to a "~" folder under the working directory.
    monkeypatch.setenv("HOME", str(deck.parent))
    monkeypatch.setenv("USERPROFILE", str(deck.parent))
    work = deck.parent / "work"
    work.mkdir()
    monkeypatch.chdir(work)
    if entry == "run_python":
        result = json.loads(sandbox_tools.run_python(purpose="t", code=_write("first", "FIRST-V1"), deck_id="~/deck"))
        assert "error" not in result, result
        assert "FIRST-V1" in _texts(deck / "output.pptx")
    else:
        assert tools.generate_pptx("~/deck")["output_path"] == str(deck / "output.pptx")
        assert "FIRST-V0" in _texts(deck / "output.pptx")
    assert not (work / "~").exists()
