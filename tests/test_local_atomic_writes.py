# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""Local deck files are replaced whole: a concurrent reader never sees half a write.

A probe wraps every text file opened for writing: it writes half the text, lets a
"reader" read the target path, then writes the rest. With an in-place write the
reader sees the torn half; with temp file + os.replace it sees the old file.
"""

import builtins
import io
import json
import sys
from pathlib import Path

import pytest

_local = str(Path(__file__).resolve().parent.parent / "servers" / "local")
if _local not in sys.path:
    sys.path.insert(0, _local)

import sandbox  # noqa: E402  (servers/local)
import sandbox_tools  # noqa: E402  (servers/local)
from sdpm.utils.io import write_json, write_text_atomic  # noqa: E402

_real_open = io.open


class _HalfWriteProbe:
    """Patch open(): mid-write, read *target* and record what a reader would see."""

    def __init__(self, monkeypatch, target: Path):
        self.target = target
        self.seen: list[str] = []
        probe = self

        class _File:
            def __init__(self, f):
                self._f = f

            def write(self, s):
                half = len(s) // 2
                self._f.write(s[:half])
                self._f.flush()
                probe.seen.append(_real_open(probe.target, encoding="utf-8").read())
                return self._f.write(s[half:]) + half

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return self._f.__exit__(*exc)

            def __getattr__(self, name):
                return getattr(self._f, name)

        def fake_open(file, mode="r", *args, **kwargs):
            f = _real_open(file, mode, *args, **kwargs)
            return _File(f) if ("w" in mode or "x" in mode) and "b" not in mode else f

        monkeypatch.setattr(io, "open", fake_open)
        monkeypatch.setattr(builtins, "open", fake_open)


def test_write_text_atomic_reader_sees_old_or_new(tmp_path: Path, monkeypatch):
    target = tmp_path / "outline.md"
    target.write_text("- [a] A\n- [b] B\n", encoding="utf-8")
    probe = _HalfWriteProbe(monkeypatch, target)
    write_text_atomic(target, "- [a] A2\n- [b] B2\n")
    assert probe.seen == ["- [a] A\n- [b] B\n"]
    assert target.read_text(encoding="utf-8") == "- [a] A2\n- [b] B2\n"
    assert [p.name for p in tmp_path.iterdir()] == ["outline.md"]


def test_write_json_reader_sees_old_or_new(tmp_path: Path, monkeypatch):
    target = tmp_path / "deck.json"
    target.write_text('{"name": "old"}\n', encoding="utf-8")
    probe = _HalfWriteProbe(monkeypatch, target)
    write_json(target, {"name": "new"}, suffix="\n")
    assert probe.seen == ['{"name": "old"}\n']
    assert json.loads(target.read_text(encoding="utf-8")) == {"name": "new"}


def test_failed_write_leaves_old_file_and_no_temp(tmp_path: Path, monkeypatch):
    target = tmp_path / "deck.json"
    target.write_text("old", encoding="utf-8")

    def refuse(*_a):
        raise OSError("disk full")

    monkeypatch.setattr("sdpm.utils.io.os.replace", refuse)
    with pytest.raises(OSError):
        write_text_atomic(target, "new")
    assert target.read_text(encoding="utf-8") == "old"
    assert [p.name for p in tmp_path.iterdir()] == ["deck.json"]


def _run_runner(deck: Path, code: str, monkeypatch):
    """Run the run_python runner in this process, so the probe sees its writes."""
    monkeypatch.chdir(deck)
    monkeypatch.setattr(sys, "argv", ["runner", str(deck)])
    monkeypatch.setattr(sys, "stdin", io.StringIO(code))
    exec(sandbox.make_runner(str(deck)), {"__name__": "__main__"})  # nosec B102 - the repository's own runner template, run in-process so the probe sees its writes


@pytest.mark.parametrize(
    ("rel", "code", "new"),
    [
        ("specs/outline.md", 'write_text("specs/outline.md", "- [a] A2\\n- [b] B2\\n")', "- [a] A2\n- [b] B2\n"),
        ("slides/b.json", 'write_json("slides/b.json", {"elements": [1, 2, 3]})', None),
    ],
)
def test_run_python_writes_are_atomic(tmp_path: Path, monkeypatch, rel: str, code: str, new):
    target = tmp_path / rel
    target.parent.mkdir(parents=True)
    old = "- [a] A\n- [b] B\n" if rel.endswith(".md") else '{"elements": []}\n'
    target.write_text(old, encoding="utf-8")
    probe = _HalfWriteProbe(monkeypatch, target)
    _run_runner(tmp_path, code, monkeypatch)
    assert probe.seen == [old]
    text = target.read_text(encoding="utf-8")
    assert text == new if new is not None else json.loads(text) == {"elements": [1, 2, 3]}
    assert sorted(p.name for p in target.parent.iterdir()) == [target.name]


def test_lint_rewrite_keeps_a_siblings_newer_slide(tmp_path: Path, monkeypatch):
    """A sibling rewrites slide b between the lint pass's read and its write: the newer slide stays."""
    (tmp_path / "slides").mkdir()
    (tmp_path / "deck.json").write_text('{"template": "t.pptx"}')
    slide = tmp_path / "slides" / "b.json"
    v1 = {"elements": [{"type": "textbox", "text": "v1", "x": 1, "y": 1, "w": 10, "h": 10, "_spAutoFit": True}]}
    v2 = {"elements": [{"type": "textbox", "text": "v2", "x": 1, "y": 1, "w": 10, "h": 10, "_spAutoFit": True}]}
    slide.write_text(json.dumps(v1))

    import sdpm.api
    from sdpm.engine.schema import lint

    real_lint = lint.lint_and_sanitize

    def lint_then_sibling_writes(data):
        out = real_lint(data)
        slide.write_text(json.dumps(v2))  # the sibling composer's run_python commits v2
        return out

    monkeypatch.setattr(lint, "lint_and_sanitize", lint_then_sibling_writes)

    def fake_generate(json_path=None, output_path=None, **kw):
        Path(output_path).write_bytes(b"pptx")
        return {"output_path": str(output_path), "warnings": [], "errors": {}}

    monkeypatch.setattr(sdpm.api, "generate", fake_generate)

    sandbox_tools.run_python(purpose="read only", code='print("noop")', deck_id=str(tmp_path))
    assert json.loads(slide.read_text())["elements"][0]["text"] == "v2"
