"""Every image ``src`` the builder reads goes through ``resolve_image_path``.

``resolve_image_path`` owns the rules for turning an image reference into a
file: ``icons:``/``assets:`` lookups, ``~`` expansion, paths relative to the
deck directory, and refusing ``..`` segments. These tests pin that the image
element, injected group/shape images and video posters all follow it.
"""

import io
from pathlib import Path

import pytest
from lxml import etree
from PIL import Image

from sdpm.utils.image import resolve_image_path

TEMPLATE = Path(__file__).parent.parent / "sdpm" / "templates" / "blank-light.pptx"


def _png(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    buf = io.BytesIO()
    Image.new("RGB", (4, 4), "red").save(buf, format="PNG")
    path.write_bytes(buf.getvalue())
    return path


def _builder(base_dir: Path):
    from sdpm.engine.builder import PPTXBuilder

    return PPTXBuilder(
        str(TEMPLATE),
        fonts={"fullwidth": "Meiryo", "halfwidth": "Arial"},
        default_text_color="#000000",
        base_dir=base_dir,
    )


def _pictures(builder) -> list:
    slide = builder.prs.slides[-1]
    return [s for s in slide.shapes if s.shape_type == 13]  # MSO_SHAPE_TYPE.PICTURE


def _add_image_slide(builder, src: str) -> None:
    builder.add_slide({"layout": "Blank", "elements": [
        {"type": "image", "src": src, "x": 0, "y": 0, "width": 100, "height": 100},
    ]})


def test_resolve_image_path_resolves_relative_to_base_dir(tmp_path):
    img = _png(tmp_path / "deck" / "images" / "a.png")
    assert resolve_image_path("images/a.png", base_dir=tmp_path / "deck") == img.resolve()


def test_resolve_image_path_keeps_absolute_paths(tmp_path):
    img = _png(tmp_path / "a.png")
    assert resolve_image_path(str(img), base_dir=tmp_path / "elsewhere") == img.resolve()


@pytest.mark.parametrize("src", ["images/../a.png", "assets:aws/../a", "icons:../a"])
def test_resolve_image_path_rejects_parent_segments(tmp_path, src):
    _png(tmp_path / "a.png")
    with pytest.raises(ValueError):
        resolve_image_path(src, base_dir=tmp_path)


def test_add_image_embeds_relative_src(tmp_path):
    _png(tmp_path / "images" / "a.png")
    b = _builder(tmp_path)
    _add_image_slide(b, "images/a.png")
    assert len(_pictures(b)) == 1


def test_add_image_uses_resolve_image_path_rules(tmp_path):
    deck = tmp_path / "deck"
    (deck / "images").mkdir(parents=True)
    _png(tmp_path / "a.png")
    b = _builder(deck)
    _add_image_slide(b, "images/../../a.png")
    assert _pictures(b) == []


def test_injected_images_use_resolve_image_path_rules(tmp_path):
    deck = tmp_path / "deck"
    deck.mkdir()
    _png(tmp_path / "a.png")
    _png(deck / "b.png")
    b = _builder(deck)
    b.add_slide({"layout": "Blank", "elements": []})
    slide = b.prs.slides[-1]
    r_embed = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}embed"
    xml_el = etree.Element("root")
    etree.SubElement(xml_el, "blip").set(r_embed, "rIdOut")
    etree.SubElement(xml_el, "blip").set(r_embed, "rIdIn")
    b._reattach_xml_images(slide, xml_el, {"rIdOut": "../a.png", "rIdIn": "b.png"})
    embeds = [el.get(r_embed) for el in xml_el.iter("blip")]
    assert embeds[0] == "rIdOut"  # left unmapped
    assert embeds[1] != "rIdIn"  # remapped to the added part


# ``icons:``/``assets:`` references: the asset lookup itself refuses ``..``, so
# every caller (PPTX builder, HTML assembly, the pre-build asset check) gets it.


@pytest.fixture
def outside_asset(tmp_path, monkeypatch):
    """An image one level above a stand-in assets directory, and the ref that names it."""
    import sdpm.knowledge.assets as assets_mod

    assets_dir = tmp_path / "assets"
    (assets_dir / "aws").mkdir(parents=True)
    monkeypatch.setattr(assets_mod, "ASSETS_DIR", assets_dir)
    _png(tmp_path / "outside" / "evil.png")
    return "assets:../outside/evil"


@pytest.mark.parametrize("ref", ["assets:../x/y", "assets:aws/../x", "icons:../x", "../x"])
def test_resolve_asset_path_rejects_parent_segments(ref):
    from sdpm.knowledge.assets import resolve_asset_path

    with pytest.raises(ValueError):
        resolve_asset_path(ref)


def test_check_asset_exists_refuses_parent_segments(outside_asset):
    from sdpm.knowledge.assets import check_asset_exists

    assert check_asset_exists(outside_asset) is False


def test_html_asset_ref_with_parent_segment_is_not_embedded(tmp_path, outside_asset):
    from sdpm.engine.html.assemble import _Resolver

    warnings: list[str] = []
    resolver = _Resolver(tmp_path / "deck", "light", warnings.append)
    assert resolver.path(outside_asset, "slide 1") is None
    assert any("'..'" in w for w in warnings)


def test_injected_image_with_parent_segment_warns(tmp_path, capsys):
    deck = tmp_path / "deck"
    deck.mkdir()
    _png(tmp_path / "a.png")
    b = _builder(deck)
    b.add_slide({"layout": "Blank", "elements": []})
    b._reattach_xml_images(b.prs.slides[-1], etree.Element("root"), {"rId1": "../a.png"})
    assert "image skipped" in capsys.readouterr().err
