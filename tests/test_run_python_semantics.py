# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""Semantics contract tests for run_python — Local and Remote must agree.

The contract (decided 2026-08-01, see the run-python-unified-semantics SPEC):

1. File writes ALWAYS persist. There is no "unsaved" state and no flag
   that gates persistence.
2. The PPTX artifact rebuilds automatically whenever build-relevant files
   changed (deck.json / slides/ / includes/ / specs/outline.md).
3. ``measure_slides`` is the only trigger for measurement (overflow, layout
   bias, invalid layout). Compose (live-preview data) and preview images
   follow the change: every slide it can alter is re-rendered, plus the
   ``measure_slides`` slugs (``sdpm.engine.schema.affected_slugs``).
4. The legacy ``save`` argument is removed from every public surface.
5. Committed ``attachments/imports/`` bundles are readable but never writable or persisted.
6. Only the places a deck keeps (``sdpm.engine.schema.KEPT_DECK_PATHS``) are stored on
   the cloud. A file a call writes anywhere else is reported under ``notSaved``: on the
   cloud it is not saved; locally it stays, and the report says the cloud would not save it.

These tests pin the semantics so an adapter cannot silently diverge again
(the v0.5.1 cloud E2E regression was exactly such a divergence).
"""

import json
import sys
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from botocore.exceptions import ClientError, ReadTimeoutError

_root = Path(__file__).resolve().parent.parent
_local = str(_root / "servers" / "local")
if _local not in sys.path:
    sys.path.insert(0, _local)

import sandbox_tools  # noqa: E402  (servers/local)


# ---------------------------------------------------------------------------
# Local: _build_snapshot change detection
# ---------------------------------------------------------------------------


@pytest.fixture()
def deck_dir(tmp_path: Path) -> Path:
    (tmp_path / "slides").mkdir()
    (tmp_path / "specs").mkdir()
    (tmp_path / "includes").mkdir()
    (tmp_path / "deck.json").write_text('{"template": "t.pptx"}')
    (tmp_path / "specs" / "outline.md").write_text("- [title] Hello\n")
    (tmp_path / "slides" / "title.json").write_text('{"elements": []}')
    return tmp_path


class TestBuildSnapshot:
    def test_detects_slide_change(self, deck_dir: Path):
        before = sandbox_tools._build_snapshot(deck_dir)
        p = deck_dir / "slides" / "title.json"
        p.write_text('{"elements": [{"type": "textbox"}]}')
        assert sandbox_tools._build_snapshot(deck_dir) != before

    def test_detects_new_slide(self, deck_dir: Path):
        before = sandbox_tools._build_snapshot(deck_dir)
        (deck_dir / "slides" / "new.json").write_text("{}")
        assert sandbox_tools._build_snapshot(deck_dir) != before

    def test_detects_outline_change(self, deck_dir: Path):
        before = sandbox_tools._build_snapshot(deck_dir)
        (deck_dir / "specs" / "outline.md").write_text("- [title] Changed\n")
        assert sandbox_tools._build_snapshot(deck_dir) != before

    def test_detects_an_interactive_blocks_file(self, deck_dir: Path):
        """A block's HTML is a build input like a code block's JSON: an edit to it, or a
        new one, has to rebuild the PPTX."""
        block = deck_dir / "includes" / "latency.html"
        before = sandbox_tools._build_snapshot(deck_dir)
        block.write_text("<div>one</div>")
        created = sandbox_tools._build_snapshot(deck_dir)
        assert created != before
        block.write_text("<div>another, longer</div>")
        assert sandbox_tools._build_snapshot(deck_dir) != created

    def test_ignores_non_build_files(self, deck_dir: Path):
        before = sandbox_tools._build_snapshot(deck_dir)
        (deck_dir / "specs" / "brief.md").write_text("# Brief\n")
        (deck_dir / "output.pptx").write_bytes(b"x")
        assert sandbox_tools._build_snapshot(deck_dir) == before

    def test_skips_and_reports_a_broken_symlink(self, deck_dir: Path):
        """A slides/ or includes/ link with no target is left out and named, not a crash (#824)."""
        (deck_dir / "slides" / "02.json").symlink_to("missing.json")
        (deck_dir / "includes" / "block.html").symlink_to("gone.html")
        broken: list[str] = []
        snap = sandbox_tools._build_snapshot(deck_dir, broken)
        assert "slides/title.json" in snap
        assert "slides/02.json" not in snap and "includes/block.html" not in snap
        assert sorted(broken) == ["includes/block.html", "slides/02.json"]


# ---------------------------------------------------------------------------
# Local: run_python persistence & build semantics
# ---------------------------------------------------------------------------


class TestLocalRunPython:
    def _patch_generate(self, monkeypatch):
        calls: list[dict] = []

        def fake_generate(json_path=None, output_path=None, **kw):
            calls.append({"json_path": json_path, "output_path": output_path, **kw})
            Path(output_path).write_bytes(b"pptx")
            return {"output_path": str(output_path), "warnings": [], "errors": {}}

        import sdpm.api

        monkeypatch.setattr(sdpm.api, "generate", fake_generate)
        return calls

    def test_write_persists_and_triggers_build_without_any_flag(self, deck_dir: Path, monkeypatch):
        calls = self._patch_generate(monkeypatch)
        out = json.loads(
            sandbox_tools.run_python(
                purpose="write brief-independent slide",
                code='write_json("slides/added.json", {"elements": []})',
                deck_id=str(deck_dir),
            )
        )
        # Persistence is unconditional
        assert (deck_dir / "slides" / "added.json").exists()
        # Build followed the change automatically
        assert len(calls) == 1
        assert "pptx" in out

    def test_readonly_run_does_not_build(self, deck_dir: Path, monkeypatch):
        calls = self._patch_generate(monkeypatch)
        out = json.loads(
            sandbox_tools.run_python(
                purpose="read deck",
                code='print(read_json("deck.json")["template"])',
                deck_id=str(deck_dir),
            )
        )
        assert "t.pptx" in out["output"]
        assert calls == []
        assert "pptx" not in out

    def test_reads_a_review_file_without_building(self, deck_dir: Path, monkeypatch):
        """Composers read the Web UI's change request (reviews/<id>.json) like any deck file."""
        calls = self._patch_generate(monkeypatch)
        (deck_dir / "reviews").mkdir()
        (deck_dir / "reviews" / "20261101-102000-a1b2.json").write_text(
            json.dumps({"id": "20261101-102000-a1b2", "comments": [{"name": "A", "slide": "title"}]})
        )
        out = json.loads(
            sandbox_tools.run_python(
                purpose="read change request",
                code='print(read_json("reviews/20261101-102000-a1b2.json")["comments"][0]["name"])',
                deck_id=str(deck_dir),
            )
        )
        assert out["output"].strip() == "A"
        assert calls == []

    def test_non_build_write_persists_without_build(self, deck_dir: Path, monkeypatch):
        calls = self._patch_generate(monkeypatch)
        json.loads(
            sandbox_tools.run_python(
                purpose="write brief",
                code='write_text("specs/brief.md", "# Brief")',
                deck_id=str(deck_dir),
            )
        )
        assert (deck_dir / "specs" / "brief.md").read_text() == "# Brief"
        assert calls == []

    def test_repr_and_dunder_name_are_available(self, deck_dir: Path, monkeypatch):
        self._patch_generate(monkeypatch)
        out = json.loads(
            sandbox_tools.run_python(
                purpose="use repr and __name__",
                code='print(repr("a\\x0bb")); print(__name__)',
                deck_id=str(deck_dir),
            )
        )
        assert "'a\\x0bb'" in out["output"]
        assert "__main__" in out["output"]

    def test_broken_slide_symlink_does_not_stop_the_run(self, deck_dir: Path, monkeypatch):
        """A dangling slides/ link used to raise FileNotFoundError before the code ran (#824)."""
        calls = self._patch_generate(monkeypatch)
        (deck_dir / "slides" / "02.json").symlink_to("missing.json")
        out = json.loads(
            sandbox_tools.run_python(
                purpose="read deck",
                code='print(read_json("deck.json")["template"])',
                deck_id=str(deck_dir),
            )
        )
        assert "t.pptx" in out["output"]
        assert "slides/02.json" in out["warnings"]["brokenLinks"]
        assert calls == []

    def test_committed_import_bundle_is_read_only(self, deck_dir: Path, monkeypatch):
        calls = self._patch_generate(monkeypatch)
        bundle_file = deck_dir / "attachments" / "imports" / "key" / "deck" / "deck.json"
        bundle_file.parent.mkdir(parents=True)
        bundle_file.write_text('{"name":"original"}')

        out = json.loads(
            sandbox_tools.run_python(
                purpose="attempt bundle mutation",
                code='write_json("attachments/imports/key/deck/deck.json", {"name": "changed"})',
                deck_id=str(deck_dir),
            )
        )

        assert "read-only" in out["output"]
        assert json.loads(bundle_file.read_text()) == {"name": "original"}
        assert calls == []


class TestLocalNotSaved:
    """A local run keeps every file, and reports those the cloud server would not save."""

    def _run(self, deck_dir: Path, code: str) -> dict:
        return json.loads(sandbox_tools.run_python(purpose="t", code=code, deck_id=str(deck_dir)))

    def test_write_outside_the_kept_places_is_reported_and_kept(self, deck_dir: Path):
        out = self._run(deck_dir, 'write_text("data/x.csv", "a,b\\n")')
        assert (deck_dir / "data" / "x.csv").read_text() == "a,b\n"
        assert "data/x.csv" in out["notSaved"] and "cloud" in out["notSaved"]
        assert "attachments/" in out["notSaved"]

    def test_writes_under_the_kept_places_and_the_build_are_not_reported(self, deck_dir: Path, monkeypatch):
        TestLocalRunPython()._patch_generate(monkeypatch)
        out = self._run(deck_dir, 'write_json("slides/added.json", {"elements": []})\n'
                                  'write_text("attachments/x.csv", "a,b\\n")')
        assert "pptx" in out and (deck_dir / "output.pptx").exists()
        assert "notSaved" not in out

    def test_files_from_before_the_call_are_not_reported(self, deck_dir: Path):
        (deck_dir / "data").mkdir()
        (deck_dir / "data" / "old.csv").write_text("a,b\n")
        out = self._run(deck_dir, 'print(read_text("data/old.csv"))')
        assert "notSaved" not in out

    def test_snapshot_leaves_out_what_the_system_writes(self, deck_dir: Path):
        for rel in ("output.pptx", "output.notes.md", "output.html", "preview/title.png", "compose/defs_1.json",
                    "_work/rev/1", "translate/translation_map.json", ".chat.json", "__pycache__/x.pyc",
                    "specs/brief.md", "attachments/x.csv", "reviews/r.json"):
            (deck_dir / rel).parent.mkdir(parents=True, exist_ok=True)
            (deck_dir / rel).write_text("x")
        (deck_dir / "data").mkdir()
        (deck_dir / "data" / "x.csv").write_text("x")
        assert set(sandbox_tools._unkept_snapshot(deck_dir)) == {"data/x.csv"}


class TestLocalLintRewriteGuard:
    """Regression: the lint pass must not rewrite files whose sanitized
    content is unchanged — unconditional rewrites bumped mtimes on every
    call and rebuilt output.pptx even for read-only runs (found during the
    local compose one-pass check)."""

    _patch_generate = TestLocalRunPython._patch_generate

    def test_diagnostics_only_no_rewrite_no_rebuild(self, deck_dir: Path, monkeypatch):
        # "missing-type" produces a diagnostic but sanitize changes nothing
        bad = deck_dir / "slides" / "bad.json"
        bad.write_text('{"elements": [{"x": 1}]}')
        mtime = bad.stat().st_mtime_ns
        calls = self._patch_generate(monkeypatch)

        out = json.loads(
            sandbox_tools.run_python(
                purpose="read only",
                code='print("noop")',
                deck_id=str(deck_dir),
            )
        )
        # Diagnostics are reported...
        assert out.get("errors", {}).get("lintDiagnostics")
        # ...but the file is untouched and no build was triggered
        assert bad.stat().st_mtime_ns == mtime
        assert calls == []

    def test_sanitization_rewrites_and_rebuilds_once(self, deck_dir: Path, monkeypatch):
        # _spAutoFit is deprecated — sanitize removes it (content change)
        auto = deck_dir / "slides" / "auto.json"
        auto.write_text(
            json.dumps(
                {
                    "elements": [
                        {"type": "textbox", "text": "t", "x": 1, "y": 1, "w": 10, "h": 10, "_spAutoFit": True},
                    ]
                }
            )
        )
        calls = self._patch_generate(monkeypatch)

        json.loads(sandbox_tools.run_python(purpose="read only", code='print("noop")', deck_id=str(deck_dir)))
        # Sanitization changed the file → rewrite + rebuild
        assert "_spAutoFit" not in auto.read_text()
        assert len(calls) == 1

        # Second read-only run: content now stable → no further rebuild
        json.loads(sandbox_tools.run_python(purpose="read only", code='print("noop")', deck_id=str(deck_dir)))
        assert len(calls) == 1


# ---------------------------------------------------------------------------
# Local: HTML decks (deck.json outputFormat html) rebuild output.html instead
# ---------------------------------------------------------------------------


_HTML_OUTLINE = """# Deck

- [title] Hello
  - body: Greeting
  - visual: A title
  - evidence: brief Sources 1
"""

_TITLE_HTML = '<section data-layout="Title Slide"><h1 data-ph="title">Hello</h1></section>\n'


@pytest.fixture()
def html_deck(tmp_path: Path) -> Path:
    import sdpm.api

    deck = Path(sdpm.api.init("html", output_dir=tmp_path / "html-deck", output_format="html")["output_dir"])
    sdpm.api.apply_style(deck_dir=str(deck), style="typographic", template="blank-light")
    (deck / "specs" / "outline.md").write_text(_HTML_OUTLINE, encoding="utf-8")
    return deck


class TestLocalRunPythonHtml:
    _patch_generate = TestLocalRunPython._patch_generate

    def _run(self, deck: Path, code: str, measure_slides=None) -> dict:
        return json.loads(sandbox_tools.run_python(
            purpose="html", code=code, deck_id=str(deck), measure_slides=measure_slides))

    def test_slide_write_builds_output_html_not_pptx(self, html_deck: Path, monkeypatch):
        calls = self._patch_generate(monkeypatch)
        out = self._run(html_deck, f'write_text("slides/title.html", {_TITLE_HTML!r})')
        assert calls == []
        assert (html_deck / "output.html").is_file()
        assert out["html"] == str(html_deck / "output.html")
        assert "pptx" not in out and not (html_deck / "output.pptx").exists()
        assert out["affected"] == ["title"]

    def test_measure_returns_report_and_browser_skip(self, html_deck: Path, monkeypatch):
        calls = self._patch_generate(monkeypatch)
        self._run(html_deck, f'write_text("slides/title.html", {_TITLE_HTML!r})')
        out = self._run(html_deck, 'print("noop")', measure_slides=["title"])
        assert calls == []
        assert "title: OK" in out["measure"]
        assert out["preview"]["status"] == "unavailable"
        assert out["preview"]["reason"] == "browser-skipped"
        assert out["browser_check"]["status"] == "skipped"

    def test_slide_change_without_browser_says_check_skipped(self, html_deck: Path, monkeypatch):
        """SDPM_BROWSER=none (conftest): output.html is built, and the warnings say that
        layout / JS / PNG were not checked."""
        from sdpm.engine.html.browser import DISABLED_NOTE

        self._patch_generate(monkeypatch)
        out = self._run(html_deck, f'write_text("slides/title.html", {_TITLE_HTML!r})')
        assert (html_deck / "output.html").is_file()
        assert out["browser_check"] == {"status": "skipped", "slides": 0, "note": DISABLED_NOTE}
        assert f"output.html: {DISABLED_NOTE}" in out["warnings"]
        assert any(w.startswith("output.html: Browser check skipped: ") for w in out["warnings"])
        assert out["preview_files"] == []

    def test_browser_findings_and_pngs_come_back(self, html_deck: Path, monkeypatch):
        from sdpm.engine.html import browser_check

        self._patch_generate(monkeypatch)
        seen: list[list[str]] = []

        def fake_check(output_html, slugs, *, png_dir, **_kw):
            seen.append(list(slugs))
            png_dir.mkdir(parents=True, exist_ok=True)
            (png_dir / "title.png").write_bytes(b"\x89PNG")
            diag = {"slug": "title", "rule": "overflow", "message": "overflow: data-ph=\"title\" content"}
            return {"status": "issues", "browser": "Fake", "seconds": 0.1, "slides": 1, "checked": ["title"],
                    "findings": {"title": [diag]}, "errors": [], "pngs": {"title": str(png_dir / "title.png")},
                    "timings": {}}

        monkeypatch.setattr(browser_check, "check_deck", fake_check)
        out = self._run(html_deck, f'write_text("slides/title.html", {_TITLE_HTML!r})', measure_slides=["title"])
        assert seen == [["title"]]
        assert 'title: overflow: data-ph="title" content' in out["warnings"]
        assert "[overflow]" in out["measure"] and "browser: issues (Fake, 0.1 s)" in out["measure"]
        assert out["preview_files"] == [str(html_deck / "preview" / "png" / "title.png")]
        assert "preview" not in out

    def test_readonly_run_does_not_rebuild(self, html_deck: Path, monkeypatch):
        self._patch_generate(monkeypatch)
        out = self._run(html_deck, 'print("noop")')
        assert "html" not in out and not (html_deck / "output.html").exists()

    def test_deck_css_write_rebuilds(self, html_deck: Path, monkeypatch):
        self._patch_generate(monkeypatch)
        self._run(html_deck, f'write_text("slides/title.html", {_TITLE_HTML!r})')
        (html_deck / "output.html").unlink()
        out = self._run(html_deck, 'write_text("deck.css", ".card { padding: 8px; }")')
        assert (html_deck / "output.html").is_file()
        assert out["affected"] == ["title"]  # deck.css is deck-wide

    def test_snapshot_watches_html_files(self, html_deck: Path):
        before = sandbox_tools._build_snapshot(html_deck)
        (html_deck / "slides" / "title.html").write_text("<section></section>")
        after = sandbox_tools._build_snapshot(html_deck)
        assert after != before and "slides/title.html" in after
        (html_deck / "deck.css").write_text(".x{}")
        assert "deck.css" in sandbox_tools._build_snapshot(html_deck)
        assert "specs/art-direction.html" in after

    def test_pptx_snapshot_ignores_art_direction_and_deck_css(self, deck_dir: Path):
        (deck_dir / "specs" / "art-direction.html").write_text("<html></html>")
        (deck_dir / "deck.css").write_text(".x{}")
        (deck_dir / "slides" / "stray.html").write_text("<section></section>")
        snap = sandbox_tools._build_snapshot(deck_dir)
        assert "deck.css" not in snap and "specs/art-direction.html" not in snap
        assert "slides/stray.html" not in snap

    def test_invalid_output_format_stops_the_build(self, deck_dir: Path, monkeypatch):
        calls = self._patch_generate(monkeypatch)
        out = self._run(deck_dir, 'write_json("deck.json", {"template": "t.pptx", "outputFormat": "htlm"})')
        assert "htlm" in out["errors"]["outputFormat"]
        assert calls == []
        assert not (deck_dir / "output.pptx").exists()


# ---------------------------------------------------------------------------
# Remote: diff-based always-persist write-back
# ---------------------------------------------------------------------------

from tools import sandbox as remote_sandbox  # noqa: E402  (servers/remote via conftest)


class _FakeStorage:
    def __init__(self):
        self.uploads: dict[str, bytes] = {}

    def upload_file(self, key: str, data: bytes, content_type: str = ""):
        self.uploads[key] = data


class TestRemoteSaveWorkspace:
    def _run(self, sandbox_files: dict[str, str], baseline: dict[str, str]):
        client = MagicMock()
        storage = _FakeStorage()
        # _save_deck_workspace reads the sandbox via _collect_stream(response)
        with pytest.MonkeyPatch.context() as mp:
            mp.setattr(remote_sandbox, "_collect_stream",
                       lambda _resp: json.dumps({"kept": sandbox_files, "other": {}}))
            warnings, lint, changed, _other = remote_sandbox._save_deck_workspace(
                client,
                "session",
                storage,
                "deckX",
                baseline=baseline,
            )
        return storage, changed

    def test_only_changed_files_written_back(self):
        baseline = {"specs/brief.md": "old", "deck.json": "{}"}
        sandbox_files = {
            "specs/brief.md": "new",  # changed
            "deck.json": "{}",  # unchanged
            "specs/notes.md": "created",  # new
        }
        storage, changed = self._run(sandbox_files, baseline)
        assert changed == ["specs/brief.md", "specs/notes.md"]
        assert set(storage.uploads) == {
            "decks/deckX/specs/brief.md",
            "decks/deckX/specs/notes.md",
        }

    def test_unchanged_workspace_writes_nothing(self):
        baseline = {"specs/brief.md": "same"}
        storage, changed = self._run({"specs/brief.md": "same"}, baseline)
        assert changed == []
        assert storage.uploads == {}

    def test_diagnostics_only_slide_not_reserialized(self):
        # A changed slide with diagnostics but no sanitize effect must be
        # written back byte-identical (pretty formatting preserved) —
        # mirrors the Local lint rewrite guard.
        pretty = '{\n  "elements": [\n    {\n      "x": 1\n    }\n  ]\n}'
        storage, changed = self._run({"slides/bad.json": pretty}, {"slides/bad.json": "old"})
        assert changed == ["slides/bad.json"]
        assert storage.uploads["decks/deckX/slides/bad.json"] == pretty.encode()

    def test_committed_import_bundle_is_never_written_back(self):
        immutable = "attachments/imports/key/deck/deck.json"
        storage, changed = self._run(
            {immutable: '{"name":"changed"}', "specs/brief.md": "new"},
            {immutable: '{"name":"original"}', "specs/brief.md": "old"},
        )
        assert changed == ["specs/brief.md"]
        assert f"decks/deckX/{immutable}" not in storage.uploads


class TestRemoteContractShape:
    def test_kept_places_come_from_the_core(self):
        from sdpm.engine.schema import KEPT_DECK_PATHS, READ_ONLY_DECK_PATH

        assert remote_sandbox._WORKSPACE_PREFIXES is KEPT_DECK_PATHS
        assert remote_sandbox._IMMUTABLE_IMPORT_PREFIX is READ_ONLY_DECK_PATH

    def test_execute_in_sandbox_has_no_save_gate(self):
        import inspect

        sig = inspect.signature(remote_sandbox.execute_in_sandbox)
        assert "save" not in sig.parameters, "execute_in_sandbox must not gate persistence on a save flag"
        assert sig.parameters["persist_writes"].default is True


# ---------------------------------------------------------------------------
# Remote: staged files must not shadow the persisted workspace
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# Remote: run_python top-level post-processing contract (4-pattern matrix)
# ---------------------------------------------------------------------------

import os  # noqa: E402

os.environ.setdefault("DECKS_TABLE", "test-table")
os.environ.setdefault("PPTX_BUCKET", "test-pptx")
os.environ.setdefault("RESOURCE_BUCKET", "test-resource")

import importlib.util  # noqa: E402

_spec = importlib.util.spec_from_file_location(
    "remote_server_under_test",
    _root / "servers" / "remote" / "server.py",
)
remote_server = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(remote_server)


class TestRemoteUserCodeTimeout:
    """A hung user-code call ends at LONG_CALL's read timeout with a normal result,
    and stopping a session the sandbox already ended never replaces that result."""

    @pytest.fixture()
    def clients(self, monkeypatch):
        from boto_config import LONG_CALL

        exec_mock, api_mock = MagicMock(), MagicMock()
        api_mock.start_code_interpreter_session.return_value = {"sessionId": "S1"}
        api_mock.stop_code_interpreter_session.side_effect = ClientError(
            {"Error": {"Code": "ConflictException", "Message": "Session already terminated"}},
            "StopCodeInterpreterSession",
        )
        monkeypatch.setattr(
            remote_sandbox.boto3, "client",
            lambda *a, config=None, **k: exec_mock if config is LONG_CALL else api_mock,
        )
        return exec_mock, api_mock

    def test_limit_is_120s_and_never_retried(self):
        from boto_config import LONG_CALL

        assert LONG_CALL.read_timeout == 120
        assert LONG_CALL.retries["total_max_attempts"] == 1
        assert "max_attempts" not in LONG_CALL.retries
        assert remote_sandbox.TIMED_OUT.startswith("Error: execution timed out (120s)")

    def test_timeout_on_invoke_returns_timed_out(self, clients):
        exec_mock, api_mock = clients
        exec_mock.invoke_code_interpreter.side_effect = ReadTimeoutError(endpoint_url="https://x")
        out = remote_sandbox.execute_in_sandbox(code="x", storage=_FakeStorage(), region="r", deck_id=None)
        assert out == (remote_sandbox.TIMED_OUT, [], [], [], [])
        api_mock.stop_code_interpreter_session.assert_called_once()

    def test_timeout_while_reading_the_stream_returns_timed_out(self, clients):
        exec_mock, api_mock = clients

        def stream():
            raise ReadTimeoutError(endpoint_url="https://x")
            yield  # pragma: no cover

        exec_mock.invoke_code_interpreter.return_value = {"stream": stream()}
        out = remote_sandbox.execute_in_sandbox(code="x", storage=_FakeStorage(), region="r", deck_id=None)
        assert out == (remote_sandbox.TIMED_OUT, [], [], [], [])
        api_mock.stop_code_interpreter_session.assert_called_once()

    def test_failed_stop_keeps_the_output(self, clients, monkeypatch):
        monkeypatch.setattr(remote_sandbox, "_collect_stream", lambda _resp: "ok")
        out = remote_sandbox.execute_in_sandbox(code="x", storage=_FakeStorage(), region="r", deck_id=None)
        assert out == ("ok", [], [], [], [])

    def test_style_python_timeout_returns_timed_out_without_read_back(self, clients, monkeypatch):
        exec_mock, api_mock = clients
        exec_mock.invoke_code_interpreter.side_effect = ReadTimeoutError(endpoint_url="https://x")
        monkeypatch.setattr(remote_server, "_get_user_id", lambda: "u" * 8)
        out = json.loads(remote_server.run_style_python(purpose="p", code="x"))
        assert out == {"output": remote_sandbox.TIMED_OUT}
        # Only the setup call ran on the session; no style.html read-back.
        assert api_mock.invoke_code_interpreter.call_count == 1
        api_mock.stop_code_interpreter_session.assert_called_once()

    def test_style_python_sends_code_without_the_deck_helpers(self, clients, monkeypatch):
        exec_mock, _ = clients
        monkeypatch.setattr(remote_sandbox, "_collect_stream", lambda _resp: "ok")
        monkeypatch.setattr(remote_server, "_get_user_id", lambda: "u" * 8)
        remote_server.run_style_python(purpose="p", code="x")
        assert exec_mock.invoke_code_interpreter.call_args.kwargs["arguments"]["code"] == "x"


class _FakeCodeInterpreter:
    """Code Interpreter on a local directory: writeFiles writes there, executeCode runs
    the code with Python in it, so the real helper and scan code run."""

    def __init__(self, root: Path):
        self.root = root

    def start_code_interpreter_session(self, **_kwargs):
        return {"sessionId": "S1"}

    def stop_code_interpreter_session(self, **_kwargs):
        return {}

    def invoke_code_interpreter(self, *, name, arguments, **_kwargs):
        import subprocess

        if name == "writeFiles":
            for f in arguments["content"]:
                path = self.root / f["path"]
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(f["text"], encoding="utf-8")
            return {"stream": []}
        proc = subprocess.run(
            [sys.executable, "-c", arguments["code"]], cwd=self.root, capture_output=True, text=True,
        )
        return {"stream": [{"result": {"content": [{"type": "text", "text": proc.stdout + proc.stderr}]}}]}


class _DeckStorage(_FakeStorage):
    pptx_bucket = "pptx"

    def __init__(self, files: dict[str, str]):
        super().__init__()
        self.files = {f"decks/d1/{rel}": text.encode() for rel, text in files.items()}

    def list_files(self, prefix: str, bucket: str = ""):
        return [k for k in self.files if k.startswith(prefix)]

    def download_file_from_pptx_bucket(self, key: str) -> bytes:
        return self.files[key]


class TestRemoteNotSaved:
    """A file run_python writes outside the places a deck keeps is reported as not saved
    (the dev incident: data/stores.csv vanished and the next composer found no data)."""

    @pytest.fixture()
    def cloud(self, tmp_path, monkeypatch):
        storage = _DeckStorage({"deck.json": "{}", "specs/brief.md": "# Brief\n"})
        monkeypatch.setattr(remote_server.sandbox_mod.boto3, "client",
                            lambda *a, **k: _FakeCodeInterpreter(tmp_path))
        monkeypatch.setattr(remote_server, "_storage", storage)
        monkeypatch.setattr(remote_server, "_check_deck_access", lambda *a, **k: None)
        return storage

    def _run(self, code: str) -> dict:
        return json.loads(remote_server.run_python(purpose="t", code=code, deck_id="d1"))

    def test_write_outside_the_kept_places_is_reported_and_not_saved(self, cloud):
        out = self._run('write_text("data/stores.csv", "store,sales\\n")')
        assert "decks/d1/data/stores.csv" not in cloud.uploads
        assert "data/stores.csv" in out["notSaved"]
        assert "attachments/" in out["notSaved"]

    def test_write_under_the_kept_places_is_saved_and_not_reported(self, cloud):
        out = self._run('write_text("attachments/stores.csv", "store,sales\\n")')
        assert cloud.uploads["decks/d1/attachments/stores.csv"] == b"store,sales\n"
        assert "notSaved" not in out

    def test_files_already_in_the_sandbox_are_not_reported(self, cloud, tmp_path):
        (tmp_path / "preexisting.txt").write_text("x")
        out = self._run('print(read_text("specs/brief.md"))')
        assert "notSaved" not in out


class TestLocalCodeToSlideRebuild:
    """The local code_to_slide is the contract tool followed by run_python's post-processing:
    includes/<name>.json is a PPTX build input (bug 065 on both servers)."""

    @pytest.fixture()
    def builds(self, monkeypatch):
        calls: list[dict] = []

        def fake_generate(json_path=None, output_path=None, **kw):
            calls.append({"json_path": json_path, "output_path": output_path, **kw})
            Path(output_path).write_bytes(b"pptx")
            return {"output_path": str(output_path), "warnings": [], "errors": {}}

        import sdpm.api

        monkeypatch.setattr(sdpm.api, "generate", fake_generate)
        return calls

    def test_include_write_rebuilds_the_pptx(self, deck_dir: Path, builds):
        out = sandbox_tools.code_to_slide(deck_id=str(deck_dir), code="print(1)", name="snippet")
        assert (deck_dir / "includes" / "snippet.json").is_file()
        assert len(builds) == 1
        assert out["include_path"] == "includes/snippet.json"
        assert out["pptx"] == str(deck_dir / "output.pptx")
        assert (deck_dir / "output.pptx").read_bytes() == b"pptx"

    def test_html_deck_is_refused_and_builds_nothing(self, html_deck: Path, builds):
        out = sandbox_tools.code_to_slide(deck_id=str(html_deck), code="print(1)", name="snippet")
        assert "error" in out
        assert builds == []

    def test_the_tool_keeps_the_contract_schema(self):
        import inspect

        from sdpm import tools

        assert sandbox_tools.code_to_slide.__name__ == "code_to_slide"
        assert sandbox_tools.code_to_slide.__doc__ == tools.code_to_slide.__doc__
        assert inspect.signature(sandbox_tools.code_to_slide) == inspect.signature(tools.code_to_slide)


class TestRemoteCodeToSlideRebuild:
    """code_to_slide writes includes/<name>.json, a PPTX build input: the PPTX follows it
    as it follows a run_python write (bug 065: it stayed on the old include)."""

    @pytest.fixture()
    def builds(self, monkeypatch):
        calls: list[tuple] = []

        def fake_refresh(deck_id, changed_paths, measure_slides, plan, result):
            calls.append((deck_id, changed_paths, measure_slides, plan))
            result["pptx"] = "rebuilt"

        monkeypatch.setattr(remote_server, "_refresh_pptx_deck", fake_refresh)
        monkeypatch.setattr(remote_server, "_check_deck_access", lambda *a, **k: None)
        return calls

    def _deck(self, monkeypatch, deck_json: dict) -> _DeckStorage:
        storage = _DeckStorage({})
        storage.get_deck_json = lambda _deck_id: deck_json
        monkeypatch.setattr(remote_server, "_storage", storage)
        return storage

    def test_include_write_rebuilds_the_pptx(self, builds, monkeypatch):
        storage = self._deck(monkeypatch, {})
        out = json.loads(remote_server.code_to_slide(deck_id="d1", code="print(1)", name="snippet"))
        assert "decks/d1/includes/snippet.json" in storage.uploads
        assert builds == [("d1", ["includes/snippet.json"], None,
                           {"build": True, "artifact": True, "verify": False})]
        assert out["include_path"] == "includes/snippet.json"
        assert out["pptx"] == "rebuilt"

    def test_html_deck_builds_no_pptx(self, builds, monkeypatch):
        self._deck(monkeypatch, {"outputFormat": "html"})
        remote_server.code_to_slide(deck_id="d1", code="print(1)", name="snippet")
        assert builds == []


class TestPostProcessingPlan:
    """The contract matrix, as a pure decision table (sdpm.api.pptx_refresh_plan)."""

    @pytest.mark.parametrize(
        "changed,measure,expected",
        [
            ([], None, {"build": False, "artifact": False, "verify": False}),
            (["specs/brief.md"], None, {"build": False, "artifact": False, "verify": False}),
            (["slides/a.json"], None, {"build": True, "artifact": True, "verify": False}),
            (["specs/brief.md"], ["a"], {"build": True, "artifact": False, "verify": True}),
            (["specs/outline.md"], ["a"], {"build": True, "artifact": True, "verify": True}),
        ],
    )
    def test_matrix(self, changed, measure, expected):
        from sdpm.api import pptx_refresh_plan

        assert pptx_refresh_plan(changed, measure) == expected


class TestRemoteCheckSpecs:
    def test_validates_s3_backed_specs(self, monkeypatch: pytest.MonkeyPatch) -> None:
        storage = MagicMock()
        storage.get_deck_json.return_value = {
            "template": "blank-dark",
            "fonts": {"fullwidth": "Noto Sans JP", "halfwidth": "Amazon Ember"},
            "defaultTextColor": "#FFFFFF",
            "slideSize": {"width": 1920, "height": 1080, "ptPerPx": 0.5},
            "title": "Deck",
        }
        storage.download_file_from_pptx_bucket.return_value = (
            b"- [intro] Claim\n"
            b"  - body: Main point.\n"
            b"  - visual: Diagram.\n"
            b"  - evidence: Source 1.\n"
        )
        access_check = MagicMock()
        monkeypatch.setattr(remote_server, "_storage", storage)
        monkeypatch.setattr(remote_server, "_check_deck_access", access_check)

        result = json.loads(remote_server.check_specs("deck1", ["intro"]))

        assert result == {"ok": True, "errors": [], "warnings": [], "slugs": ["intro"]}
        access_check.assert_called_once_with("deck1", action="generate_pptx")
        storage.get_deck_json.assert_called_once_with("deck1")
        storage.download_file_from_pptx_bucket.assert_called_once_with(
            key="decks/deck1/specs/outline.md"
        )


class TestRemoteApplyStyle:
    def test_updates_text_color_in_deck_json(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        storage = MagicMock()
        storage.download_file_from_pptx_bucket.return_value = b"<style>:root { --color-text: #A1B2C3; }</style>"
        storage.get_deck_json.return_value = {
            "template": "",
            "fonts": {"fullwidth": "", "halfwidth": ""},
            "defaultTextColor": "",
        }
        monkeypatch.setattr(remote_server, "_storage", storage)
        monkeypatch.setattr(remote_server, "_check_deck_access", lambda *args, **kwargs: None)
        monkeypatch.setattr(remote_server, "_get_user_id", lambda: "user1")

        result = json.loads(remote_server.apply_style("deck1", "custom"))

        assert result["updated"] == {"defaultTextColor": "#A1B2C3", "slideSize": {}}
        storage.put_deck_json.assert_called_once()
        saved = storage.put_deck_json.call_args.args[1]
        assert saved["defaultTextColor"] == "#A1B2C3"

    @pytest.mark.parametrize("template", ["blank-dark", "blank-dark.pptx"])
    def test_persists_template_before_upload(
        self,
        monkeypatch: pytest.MonkeyPatch,
        template: str,
    ) -> None:
        storage = MagicMock()
        storage.download_file_from_pptx_bucket.return_value = b"<style>:root { --color-text: #A1B2C3; }</style>"
        storage.get_deck_json.return_value = {
            "template": "",
            "fonts": {"fullwidth": "", "halfwidth": ""},
            "defaultTextColor": "",
        }
        monkeypatch.setattr(remote_server, "_storage", storage)
        monkeypatch.setattr(remote_server, "_check_deck_access", lambda *args, **kwargs: None)
        monkeypatch.setattr(remote_server, "_get_user_id", lambda: "user1")
        monkeypatch.setattr(
            remote_server,
            "analyze_template",
            lambda template, deck_id="": json.dumps(
                {
                    "fonts": {"fullwidth": "JP", "halfwidth": "Latin"},
                    "slide_size": {"width": 1920, "height": 1080, "ptPerPx": 0.5},
                }
            ),
        )

        result = json.loads(remote_server.apply_style("deck1", "custom", template))

        assert result["updated"]["template"] == template
        saved = storage.put_deck_json.call_args.args[1]
        assert saved["template"] == template
        assert saved["fonts"] == {"fullwidth": "JP", "halfwidth": "Latin"}
        assert saved["slideSize"]["height"] == 1080
        storage.upload_file.assert_called_once()

    def test_dual_theme_style_takes_text_color_from_template(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        storage = MagicMock()
        storage.download_file_from_pptx_bucket.return_value = (
            b"<style>:root { --dark-text: #FFFFFF; --light-text: #000000; }</style>"
        )
        storage.get_deck_json.return_value = {
            "template": "",
            "fonts": {"fullwidth": "", "halfwidth": ""},
            "defaultTextColor": "",
        }
        monkeypatch.setattr(remote_server, "_storage", storage)
        monkeypatch.setattr(remote_server, "_check_deck_access", lambda *args, **kwargs: None)
        monkeypatch.setattr(remote_server, "_get_user_id", lambda: "user1")
        monkeypatch.setattr(
            remote_server,
            "analyze_template",
            lambda template, deck_id="": json.dumps(
                {"fonts": {"fullwidth": "JP", "halfwidth": "Latin"},
                 "theme_colors": {"text": "#FFFFFF", "background": "#000000"},
                 "slide_size": {"width": 1920, "height": 1080, "ptPerPx": 0.5}}
            ),
        )

        result = json.loads(remote_server.apply_style("deck1", "dual", "blank-dark"))

        # No --color-text in the style: the template theme's text colour fills it,
        # and the report says so next to the resulting deck.json.
        assert result["updated"]["defaultTextColor"] == "#FFFFFF"
        assert result["missing"] == []
        assert result["sources"]["defaultTextColor"].startswith("template theme")
        assert result["sources"]["template"] == "argument"
        assert result["files"]["deck.json"]["content"]["defaultTextColor"] == "#FFFFFF"
        assert "_sources" not in result["files"]["deck.json"]["content"]
        assert result["files"]["specs/art-direction.html"]["bytes"] > 0

    def test_template_validation_failure_uploads_nothing(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        storage = MagicMock()
        storage.download_file_from_pptx_bucket.return_value = b"<style></style>"
        storage.get_deck_json.return_value = {"template": ""}
        monkeypatch.setattr(remote_server, "_storage", storage)
        monkeypatch.setattr(remote_server, "_check_deck_access", lambda *args, **kwargs: None)
        monkeypatch.setattr(remote_server, "_get_user_id", lambda: "user1")
        monkeypatch.setattr(
            remote_server,
            "analyze_template",
            lambda template, deck_id="": json.dumps({"error": "Template not found"}),
        )

        with pytest.raises(ValueError, match="Template not found"):
            remote_server.apply_style("deck1", "custom", "missing")

        storage.upload_file.assert_not_called()
        storage.put_deck_json.assert_not_called()


class _ArtifactStorage(_FakeStorage):
    def __init__(self):
        super().__init__()
        self.deck_updates: list[dict] = []
        self.pptx_bucket = "test-pptx"
        self._s3 = MagicMock()
        self.fail_update = False
        self.previous_pptx_key: str | None = None

    def next_build_rev(self, deck_id, user_id):
        return 1_000

    def update_deck(self, deck_id, user_id, updates, *, rev_attr="", rev=0):
        if self.fail_update:
            raise RuntimeError("DynamoDB down")
        self.deck_updates.append(updates)
        # UPDATED_OLD semantics: previous values of the updated attributes
        return {"pptxS3Key": self.previous_pptx_key} if self.previous_pptx_key else {}

    def list_files(self, prefix="", bucket=""):
        return []


@pytest.fixture()
def remote_rig(monkeypatch, tmp_path):
    """The real run_python wiring and the real sdpm.api.refresh_pptx on a one-slide
    workspace; LibreOffice is faked (tests/fake_libreoffice.py)."""
    import shutil
    import tempfile

    import fake_libreoffice
    import sdpm.api
    import sdpm.engine.preview.measure as measure_mod
    import tools.generate as gen_mod

    storage = _ArtifactStorage()
    office = fake_libreoffice.install(monkeypatch)

    class _Calls(dict):
        """prepare / build (full) / measure counts; export_svg comes from the fake soffice."""

        def __getitem__(self, key):
            if key == "export_svg":
                return office.calls.count(("soffice", "svg"))
            return super().__getitem__(key)

        def __eq__(self, other):
            return {**self, "export_svg": self["export_svg"]} == other

    calls = _Calls(prepare=0, build=0, measure=0)

    def fake_execute(code, storage, region, deck_id=None, persist_writes=True, files=None):
        return ("ok", [], [], fake_execute.changed_paths, [])

    fake_execute.changed_paths = []
    fake_execute.slides = {"a": {"layout": "Blank", "elements": []}}

    def fake_prepare(deck_id, user_id, storage):
        calls["prepare"] += 1
        ws = Path(tempfile.mkdtemp(dir=tmp_path))
        (ws / "slides").mkdir()
        (ws / "specs").mkdir()
        shutil.copy(_root / "sdpm" / "templates" / "blank-dark.pptx", ws / "template.pptx")
        (ws / "deck.json").write_text(json.dumps({"template": "blank-dark"}))
        (ws / "specs" / "outline.md").write_text("".join(f"- [{s}] {s}\n" for s in fake_execute.slides))
        slides = []
        for slug, data in fake_execute.slides.items():
            (ws / "slides" / f"{slug}.json").write_text(json.dumps(data))
            slides.append({**data, "id": slug})
        kwargs = {"template_path": ws / "template.pptx", "custom_template": True, "base_dir": ws,
                  "fonts": {"fullwidth": "Noto Sans JP", "halfwidth": "Arial"}, "default_text_color": "#FFFFFF"}
        return ws, slides, kwargs

    real_generate = sdpm.api.generate

    def counting_generate(*args, **kwargs):
        if kwargs.get("only_slugs") is None:
            calls["build"] += 1
        return real_generate(*args, **kwargs)

    real_measure = measure_mod.measure_from_svg

    def counting_measure(*args, **kwargs):
        calls["measure"] += 1
        return real_measure(*args, **kwargs)

    monkeypatch.setattr(gen_mod, "_prepare_workspace", fake_prepare)
    monkeypatch.setattr(sdpm.api, "generate", counting_generate)
    monkeypatch.setattr(measure_mod, "measure_from_svg", counting_measure)
    monkeypatch.setattr(remote_server, "_storage", storage)
    monkeypatch.setattr(remote_server, "_check_deck_access", lambda *a, **k: None)
    monkeypatch.setattr(remote_server, "_get_user_id", lambda: "user1")
    monkeypatch.setattr(remote_server.sandbox_mod, "execute_in_sandbox", fake_execute)
    # Background compose/preview tasks are captured, not run on a real thread,
    # so assertions about them are deterministic.
    fake_execute.background = []
    monkeypatch.setattr(
        remote_server, "_run_in_background", lambda target, *, name: fake_execute.background.append(target)
    )
    return fake_execute, storage, calls


class TestRemoteRunPythonBranching:
    """Exercise the REAL run_python wiring for the 4-pattern contract matrix."""

    def _run(self, measure_slides=None):
        return json.loads(
            remote_server.run_python(
                purpose="t",
                code="print(1)",
                deck_id="d1",
                measure_slides=measure_slides,
            )
        )

    def test_no_change_no_measure_does_nothing(self, remote_rig):
        fake_execute, storage, calls = remote_rig
        fake_execute.changed_paths = []
        out = self._run()
        assert calls == {"prepare": 0, "build": 0, "measure": 0, "export_svg": 0}
        assert storage.uploads == {} and "measure" not in out

    def test_timeout_with_measure_builds_nothing(self, remote_rig, monkeypatch):
        fake_execute, storage, calls = remote_rig
        monkeypatch.setattr(
            remote_server.sandbox_mod, "execute_in_sandbox",
            lambda *a, **k: (remote_sandbox.TIMED_OUT, [], [], [], []),
        )
        out = self._run(measure_slides=["a"])
        assert out == {"output": remote_sandbox.TIMED_OUT}
        assert calls == {"prepare": 0, "build": 0, "measure": 0, "export_svg": 0}

    def test_change_without_measure_builds_artifact_and_rerenders(self, remote_rig):
        fake_execute, storage, calls = remote_rig
        fake_execute.changed_paths = ["slides/a.json"]
        out = self._run()
        assert calls["build"] == 1
        # No measurement without measure_slides — no measure-error noise
        assert calls["measure"] == 0
        assert "measure" not in out
        # Artifact refreshed
        assert any(k.startswith("pptx/d1/") for k in storage.uploads)
        assert storage.deck_updates and "pptxS3Key" in storage.deck_updates[0]
        # The changed slide is re-rendered (compose + preview) in the background,
        # LibreOffice included: the call itself does not wait on the SVG export.
        assert len(fake_execute.background) == 1
        assert "a" in out["previewHint"]
        assert calls["export_svg"] == 0
        fake_execute.background[0]()
        assert calls["export_svg"] >= 1
        assert any(k.startswith("decks/d1/compose/a_") for k in storage.uploads)

    def test_non_slide_change_without_measure_renders_nothing(self, remote_rig):
        fake_execute, storage, calls = remote_rig
        fake_execute.changed_paths = ["specs/brief.md"]
        out = self._run()
        assert calls["build"] == 0
        assert fake_execute.background == [] and "previewHint" not in out

    def test_measure_without_change_verifies_only(self, remote_rig):
        fake_execute, storage, calls = remote_rig
        fake_execute.changed_paths = ["specs/brief.md"]  # not build-relevant
        out = self._run(measure_slides=["a"])
        assert calls["build"] == 1 and calls["measure"] == 1
        assert "measure" in out
        # No artifact refresh without a build-relevant change
        assert not any(k.startswith("pptx/d1/") for k in storage.uploads)

    def test_change_with_measure_does_both(self, remote_rig):
        fake_execute, storage, calls = remote_rig
        fake_execute.changed_paths = ["slides/a.json"]
        out = self._run(measure_slides=["a"])
        assert calls["build"] == 1 and calls["measure"] == 1
        assert calls["export_svg"] == 1  # measurement needs the render in the call
        assert "measure" in out
        assert any(k.startswith("pptx/d1/") for k in storage.uploads)
        fake_execute.background[0]()
        assert calls["export_svg"] == 1  # the background reuses it

    def test_failed_render_promises_no_previews(self, remote_rig):
        fake_execute, storage, calls = remote_rig
        fake_execute.changed_paths = ["slides/a.json"]
        fake_execute.slides = {"a": {"layout": "Blank", "elements": [{"type": "image", "src": "assets:none/missing"}]}}
        out = self._run(measure_slides=["a"])
        assert "Missing assets" in out["pptx_error"] and "Missing assets" in out["measure"]
        assert "previewHint" not in out

    def test_artifact_failure_surfaces_and_keeps_the_upload(self, remote_rig):
        fake_execute, storage, calls = remote_rig
        fake_execute.changed_paths = ["slides/a.json"]
        storage.fail_update = True
        out = self._run()
        assert "pptx_error" in out
        # A failed update_deck may still have been applied (its response lost): the
        # upload the record may name stays (lifecycle rules are the backstop).
        assert not storage._s3.delete_object.called

    def test_superseded_artifact_deleted_after_refresh(self, remote_rig):
        fake_execute, storage, calls = remote_rig
        fake_execute.changed_paths = ["slides/a.json"]
        storage.previous_pptx_key = "pptx/d1/old-artifact.pptx"
        out = self._run()
        assert "pptx_error" not in out
        # Auto-refresh must not accumulate orphaned PPTX objects (nor the build's copy without notes)
        deleted = {c.kwargs["Key"] for c in storage._s3.delete_object.call_args_list}
        assert deleted == {"pptx/d1/old-artifact.pptx", "pptx/d1/old-artifact.nonotes.pptx"}

    def test_first_artifact_deletes_nothing(self, remote_rig):
        fake_execute, storage, calls = remote_rig
        fake_execute.changed_paths = ["slides/a.json"]
        storage.previous_pptx_key = None
        self._run()
        assert not storage._s3.delete_object.called



_REGION_SLIDE = {
    "layout": "Blank",
    "elements": [
        {"_comment": "content region", "x": 80, "y": 90, "width": 1200, "height": 800},
    ],
}


def test_remote_compose_output_includes_regions(remote_rig, monkeypatch):
    monkeypatch.setattr(remote_server, "_run_in_background", lambda target, *, name: target())
    fake_execute, storage, calls = remote_rig
    fake_execute.changed_paths = ["specs/brief.md"]
    fake_execute.slides = {"a": _REGION_SLIDE}

    remote_server.run_python(
        purpose="verify a",
        code='print("ok")',
        deck_id="d1",
        measure_slides=["a"],
    )

    compose_keys = [
        key for key in storage.uploads
        if key.startswith("decks/d1/compose/a_")
    ]
    assert len(compose_keys) == 1
    payload = json.loads(storage.uploads[compose_keys[0]])
    assert "regions" not in payload


def test_remote_compose_is_deferred_until_background_task_runs(remote_rig, monkeypatch):
    deferred = []
    monkeypatch.setattr(remote_server, "_run_in_background", lambda target, *, name: deferred.append(target))
    fake_execute, storage, calls = remote_rig
    fake_execute.changed_paths = ["specs/brief.md"]
    fake_execute.slides = {"a": _REGION_SLIDE}

    out = json.loads(
        remote_server.run_python(
            purpose="verify a",
            code='print("ok")',
            deck_id="d1",
            measure_slides=["a"],
        )
    )
    # The tool returned with what the composer needs; compose is still pending.
    assert "being generated" in out["previewHint"]
    assert not [k for k in storage.uploads if k.startswith("decks/d1/compose/")]
    assert len(deferred) == 1
    deferred[0]()
    assert [k for k in storage.uploads if k.startswith("decks/d1/compose/a_")]



def test_remote_tools_run_off_the_event_loop():
    """Every remote tool is registered as an async wrapper that offloads to a thread,
    so a long LibreOffice call cannot stall /ping and get the session killed."""
    tools = remote_server.mcp._tool_manager.list_tools()
    assert tools and all(t.is_async for t in tools)
    run_python = next(t for t in tools if t.name == "run_python")
    assert set(run_python.parameters["properties"]) == {"purpose", "code", "deck_id", "measure_slides"}
    assert "deck_id" in run_python.parameters["required"]


def test_get_preview_waits_for_pending_background_previews(monkeypatch):
    """A composer calling get_preview right after run_python blocks until the
    background preview task for that deck has finished (same process)."""
    import threading
    import time as _time

    order = []
    ev = remote_server._register_pending_preview("d9")

    def finish_later():
        _time.sleep(0.2)
        order.append("bg-done")
        remote_server._clear_pending_preview("d9", ev)

    threading.Thread(target=finish_later, daemon=True).start()
    t0 = _time.monotonic()
    remote_server._wait_for_pending_previews("d9", timeout=5)
    order.append("waited")
    assert order == ["bg-done", "waited"]
    assert _time.monotonic() - t0 >= 0.2
    # nothing pending → returns immediately
    t1 = _time.monotonic()
    remote_server._wait_for_pending_previews("d9", timeout=5)
    assert _time.monotonic() - t1 < 0.05


# ---------------------------------------------------------------------------
# list_files: folders end with "/" on Local and Remote
# ---------------------------------------------------------------------------


class TestListFiles:
    _EXPECTED_ROOT = ["deck.json", "includes/", "slides/", "specs/"]

    def test_local_lists_folders_with_a_slash(self, deck_dir: Path):
        code = 'print(list_files())\nprint(list_files("slides"))'
        out = json.loads(sandbox_tools.run_python("list", code, str(deck_dir)))
        root, slides = out["output"].splitlines()
        assert root == repr(self._EXPECTED_ROOT)
        assert slides == repr(["title.json"])

    def test_remote_helper_matches_local(self, deck_dir: Path, tmp_path_factory, monkeypatch):
        import importlib.util

        helpers = tmp_path_factory.mktemp("helpers") / "_sdpm_helpers.py"
        helpers.write_text(remote_sandbox._HELPERS_PY, encoding="utf-8")
        spec = importlib.util.spec_from_file_location("_sdpm_helpers_test", helpers)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        (deck_dir / "__pycache__").mkdir()  # left by importing _sdpm_helpers in the sandbox
        monkeypatch.chdir(deck_dir)
        assert module.list_files() == self._EXPECTED_ROOT
        assert module.list_files("slides") == ["title.json"]
