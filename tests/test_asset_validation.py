# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""inspect_asset and the SVG sanitizer of sdpm.knowledge.assets."""

from __future__ import annotations

import io
import time

import pytest
from lxml import etree
from PIL import Image

from sdpm.knowledge.assets.rules import MAX_ASSET_BYTES, AssetRejected
from sdpm.knowledge.assets.svg_sanitize import sanitize_svg
from sdpm.knowledge.assets.validation import inspect_asset

NS = 'xmlns="http://www.w3.org/2000/svg"'
XLINK = 'xmlns:xlink="http://www.w3.org/1999/xlink"'


def _svg(body: str, attrs: str = "") -> bytes:
    return f'<svg {NS} {XLINK} viewBox="0 0 320 100" {attrs}>{body}</svg>'.encode()


def _raster(fmt: str, size=(4, 2)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, (200, 10, 10)).save(buf, format=fmt)
    return buf.getvalue()


def _code(data: bytes, filename: str = "a.svg") -> str:
    with pytest.raises(AssetRejected) as excinfo:
        inspect_asset(data, filename)
    return excinfo.value.code


def _clean(data: bytes):
    asset = inspect_asset(data, "a.svg")
    return asset, etree.fromstring(asset.data)


# ---------------------------------------------------------------------------
# Formats, extensions, size
# ---------------------------------------------------------------------------

class TestFormats:
    def test_png(self):
        asset = inspect_asset(_raster("PNG"), "logo.PNG")
        assert (asset.format, asset.ext, asset.content_type) == ("png", ".png", "image/png")
        assert (asset.width, asset.height, asset.aspect_ratio) == (4, 2, 2.0)
        assert asset.data == _raster("PNG")  # not re-encoded
        assert asset.sanitized == {"changed": False, "visual": False, "removed": []}

    def test_jpeg_canonical_extension(self):
        data = _raster("JPEG")
        for name in ("photo.jpeg", "photo.JPG"):
            asset = inspect_asset(data, name)
            assert (asset.format, asset.ext, asset.content_type) == ("jpeg", ".jpg", "image/jpeg")
            assert asset.data == data

    def test_svg(self):
        asset = inspect_asset(_svg('<rect width="1" height="1"/>'), "logo.svg")
        assert (asset.format, asset.ext, asset.content_type) == ("svg", ".svg", "image/svg+xml")
        assert (asset.width, asset.height, asset.aspect_ratio) == (320, 100, 3.2)
        assert asset.data.startswith(b"<?xml")

    def test_svg_prolog_is_skipped_when_detecting(self):
        data = ('\ufeff<?xml version="1.0"?>\n<!-- made by hand -->\n'
                '<!DOCTYPE svg PUBLIC "-//W3C//DTD SVG 1.1//EN" "http://www.w3.org/Graphics/SVG/1.1/DTD/svg11.dtd">\n'
                f'<svg {NS} width="20px" height="10"/>').encode()
        asset = inspect_asset(data, "x.svg")
        assert (asset.width, asset.height, asset.aspect_ratio) == (20, 10, 2.0)
        assert {"doctype", "comment"} <= set(asset.sanitized["removed"])

    def test_unknown_dimensions(self):
        asset = inspect_asset(f'<svg {NS} width="10em"/>'.encode(), "x.svg")
        assert (asset.width, asset.height, asset.aspect_ratio) == (None, None, 1.0)

    def test_png_named_jpg(self):
        assert _code(_raster("PNG"), "a.jpg") == "extension_mismatch"

    def test_jpeg_named_png(self):
        assert _code(_raster("JPEG"), "a.png") == "extension_mismatch"

    def test_svg_named_png(self):
        assert _code(_svg(""), "a.png") == "extension_mismatch"

    def test_png_without_known_extension(self):
        assert _code(_raster("PNG"), "a") == "unsupported_type"
        assert _code(_raster("PNG"), "a.gif") == "unsupported_type"

    @pytest.mark.parametrize("fmt,name", [("GIF", "a.gif"), ("WEBP", "a.webp"), ("GIF", "a.png")])
    def test_gif_and_webp(self, fmt, name):
        assert _code(_raster(fmt), name) == "unsupported_type"

    def test_svgz(self):
        import gzip
        assert _code(gzip.compress(_svg("")), "a.svgz") == "unsupported_type"
        assert _code(gzip.compress(_svg("")), "a.svg") == "unsupported_type"

    def test_text_that_is_not_svg(self):
        assert _code(b"<html><svg/></html>", "a.svg") == "unsupported_type"
        assert _code(b"<svgfoo/>", "a.svg") == "unsupported_type"
        assert _code(b"<svg\x00/>", "a.svg") == "unsupported_type"

    def test_size_limits(self):
        assert _code(b"", "a.png") == "too_large"
        assert _code(b"\x89PNG\r\n\x1a\n" + b"\x00" * (MAX_ASSET_BYTES - 7), "a.png") == "too_large"

    def test_truncated_png(self):
        data = _raster("PNG", (64, 64))
        assert _code(data[: len(data) // 2], "a.png") == "image_invalid"
        assert _code(b"\x89PNG\r\n\x1a\n", "a.png") == "image_invalid"

    def test_too_many_pixels(self, monkeypatch):
        import sdpm.knowledge.assets.validation as validation
        monkeypatch.setattr(validation, "MAX_ASSET_PIXELS", 7)
        assert _code(_raster("PNG", (4, 2)), "a.png") == "too_many_pixels"


# ---------------------------------------------------------------------------
# SVG: refused
# ---------------------------------------------------------------------------

class TestSvgRefused:
    @pytest.mark.parametrize("body", [
        "<script>alert(1)</script>",
        "<SCRIPT>alert(1)</SCRIPT>",
        '<foreignObject><div xmlns="http://www.w3.org/1999/xhtml">x</div></foreignObject>',
        "<iframe/>",
        "<handler/>",
        '<rect onclick="alert(1)"/>',
        '<a href="javascript:alert(1)"><text>x</text></a>',
        '<a xlink:href=" JaVa\tScRiPt:alert(1)"><text>x</text></a>',
        '<a href="vbscript:msgbox(1)"/>',
        '<a href="data:text/html,&lt;script&gt;alert(1)&lt;/script&gt;"/>',
        '<image href="data:image/svg+xml;base64,PHN2Zy8+"/>',
        '<a href="#x"><set attributeName="href" to="javascript:alert(1)"/></a>',
        '<a href="#x"><animate attributeName="xlink:href" values="javascript:alert(1)"/></a>',
        '<rect><set attributeName="onclick" to="alert(1)"/></rect>',
        '<rect style="fill:\\75rl(http://x)"/>',
        '<rect style="width:expression(alert(1))"/>',
        '<style>rect { background: javascript:alert(1) }</style>',
    ])
    def test_active_content(self, body):
        assert _code(_svg(body)) == "svg_active_content"

    def test_onload_on_root(self):
        assert _code(f'<svg {NS} onload="alert(1)"/>'.encode()) == "svg_active_content"

    @pytest.mark.parametrize("css", [
        "<style>rect { fill: Image-Set('http://x/a.png' 1x) }</style>",
        "<style>rect { mask: src('http://x/a') }</style>",
        '<rect style="background: -webkit-image-set(\'http://x\' 1x)"/>',
        '<rect fill="cross-fade(url(#a), url(#b))"/>',
    ])
    def test_external_css_functions(self, css):
        assert _code(_svg(css)) == "svg_external_css"

    def test_external_entity(self):
        data = (b'<?xml version="1.0"?><!DOCTYPE svg [<!ENTITY x SYSTEM "file:///etc/passwd">]>'
                b'<svg xmlns="http://www.w3.org/2000/svg"><text>&x;</text></svg>')
        assert _code(data) == "svg_invalid"

    def test_missing_namespace(self):
        assert _code(b'<svg viewBox="0 0 1 1"><rect/></svg>') == "svg_invalid"

    def test_not_well_formed(self):
        assert _code(f"<svg {NS}><rect></svg>".encode()) == "svg_invalid"


# ---------------------------------------------------------------------------
# SVG: removed
# ---------------------------------------------------------------------------

SVG = "{http://www.w3.org/2000/svg}"


class TestSvgRemoved:
    def test_external_image_removed_with_visual(self):
        asset, root = _clean(_svg('<image href="http://evil/x.png" width="1"/><use xlink:href="other.svg#a"/>'))
        assert root.find(f"{SVG}image").get("href") is None
        assert root.find(f"{SVG}use").get("{http://www.w3.org/1999/xlink}href") is None
        assert asset.sanitized["visual"] is True and "external_href" in asset.sanitized["removed"]

    def test_link_target_removed_without_visual(self):
        asset, root = _clean(_svg('<a href="https://example.com"><text>x</text></a>'))
        assert root.find(f"{SVG}a").get("href") is None
        assert asset.sanitized == {"changed": True, "visual": False, "removed": ["link_href"]}

    def test_local_and_raster_data_hrefs_kept(self):
        png = "data:image/png;base64,iVBORw0KGgo="
        asset, root = _clean(_svg(f'<use href="#a"/><image href="{png}"/>'))
        assert root.find(f"{SVG}use").get("href") == "#a"
        assert root.find(f"{SVG}image").get("href") == png
        assert asset.sanitized["changed"] is False

    @pytest.mark.parametrize("css", [
        "@import url(http://x/a.css); rect { fill: red }",
        "@IMPORT 'http://x/a.css'; rect { fill: red }",
    ])
    def test_import_removed(self, css):
        asset, root = _clean(_svg(f"<style>{css}</style>"))
        text = root.find(f"{SVG}style").text
        assert "import" not in text.lower() and "fill: red" in text
        assert "css_import" in asset.sanitized["removed"] and asset.sanitized["visual"] is True

    def test_uppercase_url_replaced(self):
        asset, root = _clean(_svg('<rect style="fill:URL(http://x)"/><rect fill="url( \'#grad\' )"/>'))
        first, second = root.findall(f"{SVG}rect")
        assert first.get("style") == "fill:none"
        assert second.get("fill") == "url( '#grad' )"
        assert asset.sanitized["removed"] == ["css_url"] and asset.sanitized["visual"] is True

    def test_font_face_removed(self):
        asset, root = _clean(_svg('<font-face font-family="x"><font-face-src/></font-face>'))
        assert root.find(f"{SVG}font-face") is None
        assert "font_face" in asset.sanitized["removed"] and asset.sanitized["visual"] is True

    def test_editor_leftovers_removed_without_visual(self):
        data = (f'<?xml version="1.0"?><!-- Generator: Illustrator -->'
                f'<svg {NS} xmlns:inkscape="http://www.inkscape.org/namespaces/inkscape" '
                f'xmlns:sodipodi="http://sodipodi.sourceforge.net/DTD/sodipodi-0.dtd" '
                f'inkscape:version="1.0" xml:base="http://x/">'
                f'<!-- layer --><?pi x?><metadata><rdf/></metadata>'
                f'<sodipodi:namedview/><g inkscape:label="Layer 1"><rect width="1"/></g></svg>').encode()
        asset, root = _clean(data)
        out = asset.data.decode()
        for gone in ("inkscape", "sodipodi", "metadata", "<!--", "<?pi", "xml:base"):
            assert gone not in out
        assert root.find(f"{SVG}g/{SVG}rect") is not None
        assert asset.sanitized["visual"] is False
        assert set(asset.sanitized["removed"]) == {
            "comment", "processing_instruction", "metadata", "foreign_namespace", "xml_base"}

    def test_illustrator_doctype_with_internal_entities(self):
        data = (b'<?xml version="1.0" encoding="utf-8"?>\n'
                b'<!DOCTYPE svg PUBLIC "-//W3C//DTD SVG 1.1//EN" "http://www.w3.org/Graphics/SVG/1.1/DTD/svg11.dtd" [\n'
                b'  <!ENTITY ns_ai "http://ns.adobe.com/AdobeIllustrator/10.0/">\n'
                b'  <!ENTITY ns_graphs "http://ns.adobe.com/Graphs/1.0/">\n'
                b'  <!ENTITY st0 "fill:#FF9900;">\n'
                b']>\n'
                b'<svg version="1.1" xmlns="http://www.w3.org/2000/svg" xmlns:i="&ns_ai;" '
                b'xmlns:graph="&ns_graphs;" i:viewOrigin="0 0" viewBox="0 0 40 20">'
                b'<i:pgf id="adobe_illustrator_pgf">data</i:pgf>'
                b'<style>.st0{&st0;}</style><rect class="st0" width="40" height="20"/></svg>')
        asset, root = _clean(data)
        out = asset.data.decode()
        assert "DOCTYPE" not in out and "ns.adobe.com" not in out and "pgf" not in out
        assert root.find(f"{SVG}style").text == ".st0{fill:#FF9900;}"
        assert asset.aspect_ratio == 2.0
        assert asset.sanitized["visual"] is False
        assert {"doctype", "foreign_namespace"} <= set(asset.sanitized["removed"])

    def test_output_passes_the_rules_again(self):
        once, _ = sanitize_svg(_svg('<image href="http://x"/><style>@import "x"; a{fill:url(http://y)}</style>'))
        twice, report = sanitize_svg(once)
        assert report == {"changed": False, "visual": False, "removed": []}
        assert etree.tostring(etree.fromstring(once)) == etree.tostring(etree.fromstring(twice))


def test_large_svg_is_inspected_quickly():
    body = '<path d="M0 0h10v10z"/>' * 200_000
    data = _svg(body)
    assert 4 * 1024 * 1024 < len(data) <= MAX_ASSET_BYTES
    started = time.monotonic()
    asset = inspect_asset(data, "big.svg")
    assert time.monotonic() - started < 10
    assert asset.sanitized["changed"] is False
