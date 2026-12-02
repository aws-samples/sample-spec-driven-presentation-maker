"""Video ``src`` and include ``src`` follow the same path rules as images.

``resolve_deck_path`` turns a path an element names into a file: ``~``
expanded, relative to the deck directory, no ``..`` segments. With
``confine_paths_to_base_dir`` on (MCP Remote), the resolved path must also lie
inside the deck directory. These tests pin both rule sets for images, videos
and includes, the pre-build include check, and that MCP Remote turns the
deck-directory rule on.
"""

import ast
import io
import json
from pathlib import Path

import pytest
from PIL import Image

import sdpm.utils.image as image_mod
from sdpm.engine.checks.includes import check_includes
from sdpm.utils.image import resolve_deck_path, resolve_image_path

ROOT = Path(__file__).parent.parent
TEMPLATE = ROOT / "sdpm" / "templates" / "blank-light.pptx"
PICTURE, MEDIA = 13, 16  # MSO_SHAPE_TYPE.PICTURE, MSO_SHAPE_TYPE.MEDIA


@pytest.fixture
def deck_dir_only(monkeypatch):
    monkeypatch.setattr(image_mod, "_confine_to_base_dir", True)


def _png(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    buf = io.BytesIO()
    Image.new("RGB", (4, 4), "red").save(buf, format="PNG")
    path.write_bytes(buf.getvalue())
    return path


def _file(path: Path, data: bytes = b"\0" * 16) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def _include(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps([{"type": "textbox", "text": "inc", "x": 0, "y": 0,
                                 "width": 100, "height": 50}]), encoding="utf-8")
    return path


def _build(base_dir: Path, elements: list[dict]):
    from sdpm.engine.builder import PPTXBuilder

    b = PPTXBuilder(
        str(TEMPLATE),
        fonts={"fullwidth": "Meiryo", "halfwidth": "Arial"},
        default_text_color="#000000",
        base_dir=base_dir,
    )
    b.add_slide({"layout": "Blank", "elements": elements})
    return list(b.prs.slides[-1].shapes)


def _video(src: str) -> dict:
    return {"type": "video", "src": src, "x": 0, "y": 0, "width": 100, "height": 100}


def _image(src: str) -> dict:
    return {"type": "image", "src": src, "x": 0, "y": 0, "width": 100, "height": 100}


def _count(shapes, shape_type: int) -> int:
    return sum(1 for s in shapes if s.shape_type == shape_type)


def _texts(shapes) -> list[str]:
    return [s.text_frame.text for s in shapes if s.has_text_frame]


# --- parent-directory rule: video and include (both stacks) -------------------

def test_resolve_deck_path_rejects_parent_segments(tmp_path):
    _file(tmp_path / "v.mp4")
    with pytest.raises(ValueError):
        resolve_deck_path("media/../v.mp4", base_dir=tmp_path / "deck", kind="Video")


def test_video_src_with_parent_segment_is_dropped(tmp_path):
    deck = tmp_path / "deck"
    deck.mkdir()
    _file(tmp_path / "v.mp4")
    assert _count(_build(deck, [_video("../v.mp4")]), MEDIA) == 0


def test_video_src_inside_deck_is_embedded(tmp_path):
    _file(tmp_path / "media" / "v.mp4")
    assert _count(_build(tmp_path, [_video("media/v.mp4")]), MEDIA) == 1


def test_include_src_with_parent_segment_is_skipped(tmp_path):
    deck = tmp_path / "deck"
    deck.mkdir()
    _include(tmp_path / "inc.json")
    assert "inc" not in _texts(_build(deck, [{"type": "include", "src": "../inc.json"}]))


def test_include_src_inside_deck_is_expanded(tmp_path):
    _include(tmp_path / "includes" / "inc.json")
    assert "inc" in _texts(_build(tmp_path, [{"type": "include", "src": "includes/inc.json"}]))


def test_check_includes_reports_parent_segment(tmp_path):
    deck = tmp_path / "deck"
    deck.mkdir()
    _include(tmp_path / "inc.json")
    data = {"slides": [{"id": "s1", "elements": [{"type": "include", "src": "../inc.json"}]}]}
    assert "'..'" in "\n".join(check_includes(data, deck))


# --- Local: absolute paths stay accepted --------------------------------------

def test_absolute_paths_accepted_by_default(tmp_path):
    deck = tmp_path / "deck"
    deck.mkdir()
    img = _png(tmp_path / "a.png")
    video = _file(tmp_path / "v.mp4")
    assert resolve_image_path(str(img), base_dir=deck) == img.resolve()
    assert _count(_build(deck, [_video(str(video))]), MEDIA) == 1


# --- Remote: paths must resolve inside the deck directory ---------------------

def test_deck_dir_rule_accepts_relative_and_absolute_inside(tmp_path, deck_dir_only):
    img = _png(tmp_path / "images" / "a.png")
    assert resolve_image_path("images/a.png", base_dir=tmp_path) == img.resolve()
    assert resolve_image_path(str(img), base_dir=tmp_path) == img.resolve()


def test_deck_dir_rule_rejects_absolute_outside(tmp_path, deck_dir_only):
    deck = tmp_path / "deck"
    deck.mkdir()
    img = _png(tmp_path / "a.png")
    with pytest.raises(ValueError):
        resolve_image_path(str(img), base_dir=deck)


def test_deck_dir_rule_follows_symlinks(tmp_path, deck_dir_only):
    deck = tmp_path / "deck"
    (deck / "images").mkdir(parents=True)
    img = _png(tmp_path / "a.png")
    (deck / "images" / "link.png").symlink_to(img)
    with pytest.raises(ValueError):
        resolve_image_path("images/link.png", base_dir=deck)


def test_deck_dir_rule_needs_a_base_dir(tmp_path, deck_dir_only):
    img = _png(tmp_path / "a.png")
    with pytest.raises(ValueError):
        resolve_image_path(str(img))


def test_deck_dir_rule_applies_to_every_element(tmp_path, deck_dir_only):
    deck = tmp_path / "deck"
    deck.mkdir()
    img = _png(tmp_path / "a.png")
    video = _file(tmp_path / "v.mp4")
    inc = _include(tmp_path / "inc.json")
    shapes = _build(deck, [_image(str(img)), _video(str(video)), {"type": "include", "src": str(inc)}])
    assert _count(shapes, PICTURE) == 0
    assert _count(shapes, MEDIA) == 0
    assert "inc" not in _texts(shapes)
    data = {"slides": [{"id": "s1", "elements": [{"type": "include", "src": str(inc)}]}]}
    assert "inside the deck directory" in "\n".join(check_includes(data, deck))


def test_deck_dir_rule_keeps_valid_deck_files(tmp_path, deck_dir_only):
    _png(tmp_path / "images" / "a.png")
    _file(tmp_path / "media" / "v.mp4")
    _include(tmp_path / "includes" / "inc.json")
    shapes = _build(tmp_path, [_image("images/a.png"), _video("media/v.mp4"),
                               {"type": "include", "src": "includes/inc.json"}])
    assert _count(shapes, PICTURE) == 1
    assert _count(shapes, MEDIA) == 1
    assert "inc" in _texts(shapes)


def test_remote_server_turns_on_deck_dir_rule_at_startup():
    tree = ast.parse((ROOT / "servers" / "remote" / "server.py").read_text(encoding="utf-8"))
    main_blocks = [
        n for n in tree.body
        if isinstance(n, ast.If) and isinstance(n.test, ast.Compare)
        and getattr(n.test.left, "id", None) == "__name__"
    ]
    assert main_blocks
    calls = [
        n.func.id for n in ast.walk(main_blocks[0])
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
    ]
    assert "confine_paths_to_base_dir" in calls
