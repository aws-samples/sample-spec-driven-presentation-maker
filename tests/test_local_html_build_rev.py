# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""Local HTML builds publish in build order (sdpm.engine.publish), as PPTX builds do.

Two run_python builds of one HTML deck can overlap (parallel composers). Each test
stops one build at a fixed point with events, runs the other through, then lets the
first finish: no sleeps, so each fails the same way every time without the fix.
The browser check is faked; it writes a PNG per checked slide.
"""

from __future__ import annotations

import json
import sys
import threading
from pathlib import Path

import pytest

import sdpm.api
from sdpm.engine.html import assemble, browser_check

_local = str(Path(__file__).resolve().parent.parent / "servers" / "local")
if _local not in sys.path:
    sys.path.insert(0, _local)

import sandbox_tools  # noqa: E402  (servers/local)

_WAIT = 60  # seconds; only a broken test waits this long


def _html(text: str) -> str:
    return f'<section data-layout="Title Only"><h1 data-ph="title">{text}</h1></section>\n'


def _outline(*slugs: str) -> str:
    return "# Deck\n\n" + "".join(f"- [{slug}] {slug}\n" for slug in slugs)


@pytest.fixture()
def deck(tmp_path: Path) -> Path:
    d = Path(sdpm.api.init("html", output_dir=tmp_path / "deck", output_format="html")["output_dir"])
    sdpm.api.apply_style(deck_dir=str(d), style="typographic", template="blank-light")
    (d / "specs" / "outline.md").write_text(_outline("first", "alpha"), encoding="utf-8")
    (d / "slides" / "first.html").write_text(_html("FIRST-V0"), encoding="utf-8")
    (d / "slides" / "alpha.html").write_text(_html("ALPHA-V0"), encoding="utf-8")
    return d


@pytest.fixture()
def checks(monkeypatch) -> list[dict]:
    """A fake browser check: records what it saw, writes ``<slug>.png`` holding the
    slide's own text, so a PNG tells which build drew it."""
    seen: list[dict] = []

    def fake(output_html, slugs, *, png_dir=None, **_kw):
        html = Path(output_html).read_text(encoding="utf-8")
        seen.append({"thread": threading.current_thread().name, "slugs": list(slugs), "html": html})
        pngs = {}
        for slug in slugs:
            png_dir.mkdir(parents=True, exist_ok=True)
            (png_dir / f"{slug}.png").write_text(html, encoding="utf-8")
            pngs[slug] = str(png_dir / f"{slug}.png")
        return {"status": "ok", "browser": "Fake", "seconds": 0.1, "slides": len(slugs), "checked": list(slugs),
                "findings": {}, "errors": [], "pngs": pngs, "timings": {}}

    monkeypatch.setattr(browser_check, "check_deck", fake)
    return seen


def _run(deck: Path, code: str, measure: list[str] | None = None) -> dict:
    return json.loads(sandbox_tools.run_python(purpose="t", code=code, deck_id=str(deck), measure_slides=measure))


def _write(slug: str, text: str) -> str:
    return f"write_text('slides/{slug}.html', {_html(text)!r})"


def _gate_assembly(monkeypatch, thread: str) -> tuple[threading.Event, threading.Event]:
    """Stop ``thread``'s build after it read the deck, before it writes anything."""
    read, go = threading.Event(), threading.Event()
    real = assemble.assemble_deck

    def gated(*args, **kwargs):
        if threading.current_thread().name == thread:
            read.set()
            assert go.wait(_WAIT)
        return real(*args, **kwargs)

    monkeypatch.setattr(assemble, "assemble_deck", gated)
    return read, go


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


def test_an_older_build_never_replaces_a_newer_output_html_or_preview(deck, checks, monkeypatch):
    """B reads the deck, A commits alpha and publishes, then B writes last."""
    b_read, b_go = _gate_assembly(monkeypatch, "B")
    t, box = _in_thread("B", lambda: _run(deck, _write("first", "FIRST-V1")))
    assert b_read.wait(_WAIT)
    a = _run(deck, _write("alpha", "ALPHA-V1"), measure=["alpha"])
    b_go.set()
    b = _join(t, box)

    assert "html_error" not in a and "html_error" not in b
    assert b["html"] == str(deck / "output.html")
    output = (deck / "output.html").read_text(encoding="utf-8")
    assert "ALPHA-V1" in output and "FIRST-V1" in output
    assert "ALPHA-V1" in (deck / "preview" / "alpha.html").read_text(encoding="utf-8")
    assert "ALPHA-V1" in (deck / "preview" / "png" / "alpha.png").read_text(encoding="utf-8")


def test_an_older_build_never_removes_the_previews_of_a_newer_slide(deck, checks, monkeypatch):
    """A reads the outline without beta; B adds beta and publishes its previews; A then prunes."""
    a_read, a_go = _gate_assembly(monkeypatch, "A")
    t, box = _in_thread("A", lambda: _run(deck, _write("alpha", "ALPHA-V1")))
    assert a_read.wait(_WAIT)
    code = (f"write_text('specs/outline.md', {_outline('first', 'alpha', 'beta')!r}); "
            + _write("beta", "BETA-V1"))
    b = _run(deck, code, measure=["beta"])
    a_go.set()
    _join(t, box)

    assert str(deck / "preview" / "png" / "beta.png") in b["preview_files"]
    assert "BETA-V1" in (deck / "preview" / "beta.html").read_text(encoding="utf-8")
    assert (deck / "preview" / "png" / "beta.png").is_file()
    assert "BETA-V1" in (deck / "output.html").read_text(encoding="utf-8")


def test_the_browser_check_reads_its_own_build(deck, checks, monkeypatch):
    """B's build rewrites output.html while A's browser check is about to load it."""
    real = browser_check.check_deck

    def check_after_another_build(output_html, slugs, **kwargs):
        if threading.current_thread().name == "A":
            _join(*_in_thread("B", lambda: _run(deck, _write("first", "FIRST-B"))))
        return real(output_html, slugs, **kwargs)

    monkeypatch.setattr(browser_check, "check_deck", check_after_another_build)
    a = _join(*_in_thread("A", lambda: _run(deck, _write("alpha", "ALPHA-A"), measure=["alpha"])))

    a_check = next(c for c in checks if c["thread"] == "A")
    assert "ALPHA-A" in a_check["html"] and "FIRST-B" not in a_check["html"]
    assert a["preview_files"] == [str(deck / "preview" / "png" / "alpha.png")]
    assert "FIRST-B" in (deck / "output.html").read_text(encoding="utf-8")  # B is newer


def test_previews_of_a_slide_no_longer_built_are_removed(deck, checks):
    _run(deck, _write("alpha", "ALPHA-V1"), measure=["first", "alpha"])
    assert (deck / "preview" / "alpha.html").is_file() and (deck / "preview" / "png" / "alpha.png").is_file()

    _run(deck, f"write_text('specs/outline.md', {_outline('first')!r})")

    assert not (deck / "preview" / "alpha.html").exists()
    assert not (deck / "preview" / "png" / "alpha.png").exists()
    assert (deck / "preview" / "first.html").is_file() and (deck / "preview" / "png" / "first.png").is_file()


def test_a_check_that_draws_no_png_removes_the_old_one(deck, checks, monkeypatch):
    _run(deck, _write("alpha", "ALPHA-V1"), measure=["alpha"])
    monkeypatch.setattr(browser_check, "check_deck", lambda output_html, slugs, **_kw: {
        "status": "failed", "slides": 0, "checked": [], "findings": {}, "errors": [], "pngs": {},
        "note": "Browser check failed"})

    out = _run(deck, _write("alpha", "ALPHA-V2"), measure=["alpha"])

    assert out["preview_files"] == []
    assert not (deck / "preview" / "png" / "alpha.png").exists()
    assert not list((deck / "_work").glob("build-*"))  # the private build is removed
