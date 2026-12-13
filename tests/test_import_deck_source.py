# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""import_attachment with an sdpm deck as its source: the deck copied into a new, empty deck.

The flow that keeps an original (a translation, for example): init_deck_workspace, then
import_attachment(source=<the deck>, deck_id=<the new deck>), then the edit in the new deck.
Local (a deck directory) and the AWS stack (a deck id, S3 to S3) copy the same paths and
refuse the same targets.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from sdpm import tools
from sdpm.engine.schema import COPIED_DECK_PATHS, KEPT_DECK_PATHS
from sdpm.tools.attachment.contracts import import_attachment

_ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def source() -> Path:
    deck = Path(tools.init_deck_workspace("talk")["output_dir"])
    tools.apply_style(str(deck), style="typographic", template="blank-dark")
    (deck / "specs" / "brief.md").write_text("# Brief\n", encoding="utf-8")
    (deck / "slides" / "intro.json").write_text(json.dumps({"title": "Results"}), encoding="utf-8")
    (deck / "includes").mkdir()
    (deck / "includes" / "code.json").write_text("[]", encoding="utf-8")
    bundle = deck / "attachments" / "imports" / "k1"
    bundle.mkdir(parents=True)
    (bundle / "manifest.json").write_text("{}", encoding="utf-8")
    (deck / "attachments" / "data.csv").write_text("a,b\n", encoding="utf-8")
    # Not copied: comments on the source, its dictionary, build outputs.
    (deck / "reviews").mkdir()
    (deck / "reviews" / "r1.json").write_text("{}", encoding="utf-8")
    (deck / "translate").mkdir()
    (deck / "translate" / "translation_map.json").write_text("{}", encoding="utf-8")
    (deck / "output.pptx").write_bytes(b"pptx")
    (deck / "preview").mkdir()
    return deck


def _new() -> Path:
    return Path(tools.init_deck_workspace("talk-ja")["output_dir"])


def test_copied_paths_are_kept_paths_without_reviews_and_translate() -> None:
    assert set(COPIED_DECK_PATHS) == set(KEPT_DECK_PATHS) - {"reviews/", "translate/"}


def test_a_deck_source_is_copied_into_the_new_deck(source: Path) -> None:
    target = _new()
    result = import_attachment(str(source), str(target))
    assert result["kind"] == "deck" and result["slides"] == ["intro"]
    assert result["deckJson"] == json.loads((source / "deck.json").read_text(encoding="utf-8"))
    assert (target / "deck.json").read_bytes() == (source / "deck.json").read_bytes()
    for rel in ("specs/brief.md", "specs/art-direction.html", "slides/intro.json", "includes/code.json",
                "attachments/imports/k1/manifest.json", "attachments/data.csv"):
        assert (target / rel).read_bytes() == (source / rel).read_bytes(), rel
        assert rel in result["files"]
    for rel in ("reviews", "translate", "output.pptx", "preview"):
        assert not (target / rel).exists(), rel
    # The source is left as it was.
    assert (source / "translate" / "translation_map.json").is_file()


def test_the_target_must_be_empty(source: Path) -> None:
    target = _new()
    (target / "slides" / "mine.json").write_text("{}", encoding="utf-8")
    (target / "specs" / "outline.md").write_text("- [mine] Mine\n", encoding="utf-8")
    result = import_attachment(str(source), str(target))
    assert result["error"]["code"] == "DECK_NOT_EMPTY"
    assert "slides/mine.json" in result["error"]["message"] and "specs/outline.md" in result["error"]["message"]
    assert (target / "slides" / "mine.json").read_text(encoding="utf-8") == "{}"
    assert not (target / "slides" / "intro.json").exists()


def test_a_folder_without_deck_json_and_the_deck_itself_are_refused(source: Path, tmp_path: Path) -> None:
    folder = tmp_path / "not-a-deck"
    folder.mkdir()
    assert import_attachment(str(folder), str(_new()))["error"]["code"] == "NOT_A_DECK"
    assert import_attachment(str(source), str(source))["error"]["code"] == "SAME_DECK"


def _snapshot(root: Path) -> dict[str, bytes]:
    return {p.relative_to(root).as_posix(): (p.read_bytes() if p.is_file() else b"") for p in sorted(root.rglob("*"))}


def test_a_target_inside_the_source_or_the_other_way_round_is_refused(source: Path) -> None:
    # Copying a deck into a folder of its own would copy attachments/ into itself without end.
    inner = source / "attachments" / "x"
    inner.mkdir()
    before = _snapshot(source)
    assert import_attachment(str(source), str(inner))["error"]["code"] == "SAME_DECK"
    assert _snapshot(source) == before

    outer = _new()
    nested = outer / "attachments" / "old"
    nested.mkdir(parents=True)
    (nested / "deck.json").write_text("{}", encoding="utf-8")
    before = _snapshot(outer)
    assert import_attachment(str(nested), str(outer))["error"]["code"] == "SAME_DECK"
    assert _snapshot(outer) == before


def _acp():
    p = str(_ROOT / "servers" / "local")
    if p not in sys.path:
        sys.path.insert(0, p)
    import importlib

    return importlib.import_module("server_acp")


def test_acp_takes_a_deck_source_only_from_its_deck_root(source: Path, tmp_path: Path) -> None:
    acp = _acp()
    outside = tmp_path / "outside-deck"
    outside.mkdir()
    (outside / "deck.json").write_text("{}", encoding="utf-8")
    refused = acp.import_attachment(source=str(outside), deck_id=str(_new()))
    assert "error" in refused and refused.get("kind") is None
    assert acp.import_attachment(source=str(source), deck_id=str(_new()))["kind"] == "deck"
    # Both under the deck root, one inside the other: refused, and the source is untouched.
    inner = source / "attachments" / "x"
    inner.mkdir()
    before = _snapshot(source)
    assert acp.import_attachment(source=str(source), deck_id=str(inner))["error"]["code"] == "SAME_DECK"
    assert _snapshot(source) == before


# ─── AWS stack: S3 to S3 ─────────────────────────────────────────────────────


class _Storage:
    pptx_bucket = "pptx"

    def __init__(self, objects: dict[str, bytes]) -> None:
        self.objects = dict(objects)
        self.order: list[str] = []
        self.tagged: dict[str, str] = {}

    def list_files(self, prefix: str, bucket: str = "") -> list[str]:
        return sorted(k for k in self.objects if k.startswith(prefix))

    def list_object_metadata(self, prefix: str, max_objects: int = 1000) -> list[dict]:
        return [{"Key": k, "Size": len(v)} for k, v in sorted(self.objects.items()) if k.startswith(prefix)][:max_objects]

    def download_file_from_pptx_bucket(self, key: str) -> bytes:
        return self.objects[key]

    def upload_file(self, key: str, data: bytes, content_type: str = "", tagging: str = "") -> None:
        self.objects[key] = data
        self.order.append(key)

    def upload_file_if_absent(self, key, data, content_type="", checksum_sha256="", tagging="") -> bool:
        if key in self.objects:
            return False
        self.objects[key] = data
        self.order.append(key)
        self.tagged[key] = tagging
        return True


def _remote():
    p = str(_ROOT / "servers" / "remote")
    if p not in sys.path:
        sys.path.insert(0, p)
    import importlib

    return importlib.import_module("tools.attachment")


_SOURCE = {
    "decks/src1/deck.json": b'{"title": "T"}',
    "decks/src1/specs/brief.md": b"# Brief\n",
    "decks/src1/slides/intro.json": b"{}",
    "decks/src1/attachments/imports/k1/manifest.json": b"{}",
    "decks/src1/attachments/imports/k1/deck/template.pptx": b"pptx",
    "decks/src1/reviews/r1.json": b"{}",
    "decks/src1/translate/translation_map.json": b"{}",
    "decks/new1/deck.json": b"{}",
    "decks/new1/specs/brief.md": b"",
    "decks/new1/specs/outline.md": b"",
}


def test_remote_copies_a_readable_deck_after_the_read_check() -> None:
    remote = _remote()
    storage = _Storage(_SOURCE)
    checked: list[str] = []
    result = json.loads(remote.import_attachment(
        source="src1", deck_id="new1", user_id="u1", storage=storage, check_source_deck=checked.append,
    ))
    assert checked == ["src1"]
    assert result["kind"] == "deck" and result["slides"] == ["intro"] and result["deckJson"] == {"title": "T"}
    for rel in ("deck.json", "specs/brief.md", "slides/intro.json", "attachments/imports/k1/manifest.json"):
        assert storage.objects[f"decks/new1/{rel}"] == _SOURCE[f"decks/src1/{rel}"], rel
    assert "decks/new1/reviews/r1.json" not in storage.objects
    assert "decks/new1/translate/translation_map.json" not in storage.objects
    # Bundles are written create-only with their tag, the manifest after the bundle's files.
    assert storage.tagged["decks/new1/attachments/imports/k1/manifest.json"] == "sdpm-class=attachment-bundle"
    assert storage.order[-1] == "decks/new1/attachments/imports/k1/manifest.json"


def test_remote_refuses_a_deck_the_caller_cannot_read() -> None:
    remote = _remote()
    storage = _Storage(_SOURCE)

    def deny(deck_id: str) -> None:
        raise ValueError("Access denied: not shared")

    result = json.loads(remote.import_attachment(
        source="src1", deck_id="new1", user_id="u1", storage=storage, check_source_deck=deny,
    ))
    assert result["error"]["code"] == "SOURCE_ACCESS_DENIED"
    assert storage.objects == _SOURCE


def test_remote_refuses_a_target_with_content() -> None:
    remote = _remote()
    storage = _Storage({**_SOURCE, "decks/new1/slides/mine.json": b"{}"})
    result = json.loads(remote.import_attachment(
        source="src1", deck_id="new1", user_id="u1", storage=storage, check_source_deck=lambda d: None,
    ))
    assert result["error"]["code"] == "DECK_NOT_EMPTY"
    assert "decks/new1/slides/intro.json" not in storage.objects


def test_remote_sandbox_gets_the_translate_helpers() -> None:
    p = str(_ROOT / "servers" / "remote")
    if p not in sys.path:
        sys.path.insert(0, p)
    import importlib

    sandbox = importlib.import_module("tools.sandbox")
    assert "translate_extract" in sandbox._HELPERS_IMPORT and "translate_apply" in sandbox._HELPERS_IMPORT
    written: list[list[dict]] = []

    class _Client:
        def invoke_code_interpreter(self, **kwargs):
            written.append(kwargs["arguments"]["content"])

    sandbox._inject_helpers(_Client(), "s1")
    files = {f["path"]: f["text"] for f in written[0]}
    assert set(files) == {"_sdpm_helpers.py", "_sdpm_translate_extract.py", "_sdpm_translate_apply.py"}
    assert "def write_dictionary(" in files["_sdpm_translate_extract.py"]
    assert "def apply_deck(" in files["_sdpm_translate_apply.py"]
    # The helper module and the scripts are the sandbox's own, never reported as unsaved files.
    assert set(sandbox._SANDBOX_MODULES) == set(files)


def test_remote_helpers_run_the_scripts_in_a_deck(tmp_path: Path) -> None:
    # What the Code Interpreter session runs, here as a Python process in a folder: the helper
    # module and the two scripts in the cwd, the deck's files beside them, and the user code
    # prefixed with the helper import.
    import subprocess

    sandbox = __import__("importlib").import_module("tools.sandbox")
    from sdpm.config import SCRIPTS_DIR

    (tmp_path / "_sdpm_helpers.py").write_text(sandbox._HELPERS_PY, encoding="utf-8")
    for module, script in sandbox._TRANSLATE_SCRIPTS.items():
        (tmp_path / module).write_text((SCRIPTS_DIR / script).read_text(encoding="utf-8"), encoding="utf-8")
    (tmp_path / "deck.json").write_text(json.dumps({"title": "Talk"}), encoding="utf-8")
    (tmp_path / "slides").mkdir()
    (tmp_path / "slides" / "intro.json").write_text(json.dumps({"title": "Results"}), encoding="utf-8")

    def run(code: str) -> subprocess.CompletedProcess:
        (tmp_path / "user_code.py").write_text(sandbox._HELPERS_IMPORT + code, encoding="utf-8")
        return subprocess.run(  # noqa: S603 - the test's own interpreter on the test's own file
            [sys.executable, "user_code.py"], cwd=tmp_path, capture_output=True, text=True, check=False,
        )

    done = run(
        "translate_extract()\n"
        "write_json('translate/translation_map.json', {'Talk': '講演', 'Results': '結果'})\n"
        "translate_apply()\n"
    )
    assert done.returncode == 0, done.stderr
    assert json.loads((tmp_path / "slides" / "intro.json").read_text(encoding="utf-8"))["title"] == "結果"
    assert json.loads((tmp_path / "deck.json").read_text(encoding="utf-8"))["title"] == "講演"
    again = run("translate_extract()\n")
    assert again.returncode != 0 and "FileExistsError" in again.stderr
