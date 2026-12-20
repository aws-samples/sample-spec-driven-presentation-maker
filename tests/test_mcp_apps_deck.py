# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""The deck viewer's operations in ``sdpm.tools.apps.deck`` (no server), on a dict-backed deck."""

from __future__ import annotations

import base64
import io
import json
import re
import zlib
from pathlib import Path

import pytest
from compose_fixture import BULLET, MASTER_IMAGE_ID, SLUGS, UNUSED_BULLET, compose_files
from PIL import Image

from sdpm.engine.schema import validate_specs
from sdpm.tools.apps import deck, gallery
from shared.review import slide_size_of

OUTLINE = """# Deck
## Part one
- [cover] The cover
  - body: title
- [why] Why now
- [why] Why now again
- [1: Legacy] skipped
## Part two
- [ask] The ask
"""


def _deck_json() -> dict:
    return {
        "template": "blank-dark",
        "fonts": {"fullwidth": "Noto Sans JP", "halfwidth": "Amazon Ember"},
        "defaultTextColor": "#A1B2C3",
        "slideSize": {"width": 1280, "height": 720, "ptPerPx": 0.75},
    }


#: The box of an HTML block, as fractions of its slide.
BOX = {"x": 0.25, "y": 0.25, "width": 0.5, "height": 0.5}


def _png(w: int, h: int, mode: str = "RGB") -> bytes:
    out = io.BytesIO()
    Image.new(mode, (w, h), (10, 20, 30) if mode == "RGB" else (10, 20, 30, 0)).save(out, format="PNG")
    return out.getvalue()


class Fake:
    def __init__(self, files: dict[str, str] | None = None) -> None:
        self.files = {"deck.json": json.dumps(_deck_json()), "specs/brief.md": "Brief line\n",
                      "specs/outline.md": OUTLINE} if files is None else files
        self.built = {"cover", "why"}
        self.images = {"cover": _png(2560, 1440)}
        self.opened: list[tuple[str, bool]] = []
        self.reviews: list[tuple[str, dict]] = []
        self.environment: dict | None = {"status": "unavailable", "missing": ["soffice"], "install": "x", "note": "n"}
        self.compose: dict[str, str] = {}
        self.compose_data: dict[str, bytes] = {}
        self.compose_reads: list[str] = []
        # slug → the names of its HTML block documents, and each name's bytes.
        self.blocks: dict[str, list[str]] = {}
        self.block_data: dict[str, bytes] = {}
        self.block_asks: list[tuple[str, str]] = []
        self.block_reads: list[str] = []
        self.text_reads: list[str] = []

    def read_text(self, deck_id: str, rel: str) -> str | None:
        self.text_reads.append(rel)
        return self.files.get(rel)

    def art_stamp(self, deck_id: str) -> str | None:
        """A stamp of specs/art-direction.html that changes with its text, as a server's does."""
        text = self.files.get(deck.ART_DIRECTION)
        return None if text is None else f"art-{zlib.crc32(text.encode('utf-8'))}"

    def use_fixture(self) -> None:
        """The compose payloads of tests/compose_fixture.py, under stamps like the remote's keys."""
        for name, data in compose_files().items():
            stamp = f"decks/d1/compose/{name}"
            self.compose[name.rsplit("_", 1)[0]] = stamp
            self.compose_data[stamp] = data

    def read_compose(self, deck_id: str, stamp: str) -> bytes | None:
        self.compose_reads.append(stamp)
        return self.compose_data.get(stamp)

    def with_blocks(self, slug: str, documents: list[bytes], boxes: list | None = None) -> str:
        """Give ``slug`` a compose payload with a box for each of ``documents`` (or ``boxes``
        as its ``blocks``) and the documents beside it; return the payload's stamp."""
        stamp = f"decks/d1/compose/{slug}_100.json"
        payload = json.loads(compose_files()["cover_100.json"])
        payload["blocks"] = [dict(BOX) for _ in documents] if boxes is None else boxes
        self.compose[slug] = stamp
        self.compose_data[stamp] = json.dumps(payload).encode("utf-8")
        self.blocks[slug] = [f"html/d1/block/{slug}_100_{n}.html" for n in range(len(documents))]
        self.block_data.update(zip(self.blocks[slug], documents))
        return stamp

    def block_names(self, deck_id: str, slug: str, stamp: str) -> list[str]:
        self.block_asks.append((slug, stamp))
        return list(self.blocks.get(slug, []))

    def read_block(self, deck_id: str, name: str) -> bytes | None:
        self.block_reads.append(name)
        return self.block_data.get(name)

    def access(self, **over) -> deck.DeckAccess:
        def open_(deck_id, write):
            self.opened.append((deck_id, write))
            if deck_id == "nope":
                raise ValueError("No deck at nope")

        kw = dict(
            open=open_,
            read_text=self.read_text,
            art_direction=self.art_stamp,
            slide_slugs=lambda d: set(self.built),
            previews=lambda d, fmt: {s: f"stamp-{s}" for s in self.images},
            read_preview=lambda d, fmt, slug, stamp: self.images.get(slug),
            submit_review=lambda d, body: self.reviews.append((d, body)) or {"id": "r", "message": "m"},
            preview_environment=lambda fmt: self.environment,
            compose=lambda d: dict(self.compose),
            read_compose=self.read_compose,
            blocks=self.block_names,
            read_block=self.read_block,
        )
        kw.update(over)
        return deck.DeckAccess(**kw)


# --- deck_view ---------------------------------------------------------------------------


def test_the_payload_in_outline_order() -> None:
    fake = Fake()
    got = deck.deck_view("d1", fake.access())
    assert fake.opened == [("d1", False)]
    assert got["deck_id"] == "d1" and got["format"] == "pptx" and got["slide_size"] == [1280, 720]
    assert got["brief"] == "Brief line\n" and got["outline_text"] == OUTLINE
    assert [e["title"] for e in got["outline"] if e["type"] == "section"] == ["Part one", "Part two"]
    assert got["slides"] == [
        {"slug": "cover", "message": "The cover", "built": True, "preview": "stamp-cover"},
        {"slug": "why", "message": "Why now", "built": True, "preview": None},
        {"slug": "ask", "message": "The ask", "built": False, "preview": None},
    ]
    assert got["check"] == validate_specs(_deck_json(), OUTLINE)
    assert got["preview_environment"] == fake.environment  # "why" is built and has no preview


def test_a_valid_deck_checks_ok_and_needs_no_environment() -> None:
    fake = Fake()
    fake.files["specs/outline.md"] = "- [cover] The cover\n  - body: b\n  - visual: v\n  - evidence: e\n"
    got = deck.deck_view("d1", fake.access())
    assert got["check"]["ok"] is True, got["check"]
    assert got["preview_environment"] is None


@pytest.mark.parametrize(("files", "errors"), [
    ({"specs/outline.md": OUTLINE}, ["deck.json is missing"]),
    ({}, ["deck.json is missing", "specs/outline.md is missing"]),
    ({"deck.json": "{", "specs/outline.md": OUTLINE}, ["deck.json is invalid JSON"]),
    ({"deck.json": "[1]", "specs/outline.md": OUTLINE}, ["deck.json must contain an object"]),
    ({"deck.json": "{}"}, ["specs/outline.md is missing"]),
])
def test_unusable_files_give_the_check_specs_errors(files, errors) -> None:
    got = deck.deck_view("d1", Fake(files).access())
    assert got["check"] == {"ok": False, "errors": errors, "warnings": [], "slugs": []}


def test_an_html_deck_and_a_bad_format() -> None:
    fake = Fake()
    asked = []
    fake.files["deck.json"] = json.dumps({**_deck_json(), "outputFormat": "html"})
    deck.deck_view("d1", fake.access(previews=lambda d, fmt: asked.append(fmt) or {}))
    fake.files["deck.json"] = json.dumps({**_deck_json(), "outputFormat": "pdf"})
    got = deck.deck_view("d1", fake.access(previews=lambda d, fmt: asked.append(fmt) or {}))
    assert asked == ["html", "pptx"]
    assert got["check"]["ok"] is False


def test_an_unknown_deck_raises() -> None:
    with pytest.raises(ValueError):
        deck.deck_view("nope", Fake().access())


@pytest.mark.parametrize("value", ["", "   ", None, 3, "a\x00b", "x" * 1025])
def test_bad_deck_ids(value) -> None:
    fake = Fake()
    with pytest.raises(ValueError):
        deck.deck_view(value, fake.access())
    assert fake.opened == []


def test_a_good_deck_id_is_kept_as_given() -> None:
    assert deck._deck_id("/home/me/My Deck") == "/home/me/My Deck"
    assert deck._deck_id("x" * 1024)


# --- art_direction -----------------------------------------------------------------------

#: A style of two sample slides, the second with a catalog icon to draw in.
STYLE = ('<!DOCTYPE html><html><head><title>Deck style</title><style>.slide{width:1920px}</style></head><body>\n'
         '<div class="slide">first-sample</div>\n'
         '<div class="slide">second-sample <svg class="icon"><use href="#t/x"/></svg></div>\n</body></html>')
ICON = b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><path d="M0 0h24"/></svg>'


def test_the_deck_payload_carries_a_stamp_of_the_art_direction_and_not_the_style() -> None:
    """The viewer reads the deck again every few seconds; a style is 30-60 KB."""
    fake = Fake()
    assert deck.deck_view("d1", fake.access())["art_direction"] is None
    fake.files[deck.ART_DIRECTION] = STYLE
    got = deck.deck_view("d1", fake.access())
    assert got["art_direction"] == fake.art_stamp("d1")
    assert deck.ART_DIRECTION not in fake.text_reads, "reading the deck read the style"
    assert "first-sample" not in json.dumps(got)
    fake.files[deck.ART_DIRECTION] = STYLE.replace("first-sample", "another-style")
    assert deck.deck_view("d1", fake.access())["art_direction"] != got["art_direction"]


def test_the_art_direction_is_the_style_cut_as_the_gallery_cuts_one() -> None:
    fake = Fake()
    fake.files[deck.ART_DIRECTION] = STYLE
    asked = []

    def load(ids):
        asked.append(set(ids))
        return {"t/x": ICON}

    got = deck.art_direction("d1", fake.access(), load)
    assert fake.opened == [("d1", False)]
    assert got["available"] is True and got["stamp"] == fake.art_stamp("d1")
    assert len(got["slides"]) == 2
    assert "first-sample" in got["slides"][0] and "second-sample" in got["slides"][1]
    assert ".slide{width:1920px}" in got["head"]
    assert asked == [{"t/x"}] and '<symbol id="t/x" viewBox="0 0 24 24">' in got["prelude"]
    listed = gallery.style_previews(["a"], lambda names: {"a": STYLE}, load)["previews"]["a"]
    assert {key: got[key] for key in listed} == listed
    assert "<symbol" not in fake.files[deck.ART_DIRECTION]  # the deck's file stays reference-only


@pytest.mark.parametrize("deck_json, name", [
    ('{"template": "blank-dark"}', "blank-dark"), ("{}", None), ('{"template": 3}', None), ('{"template": ""}', None),
    ("not json", None),
])
def test_the_deck_names_its_template(deck_json: str, name: str | None) -> None:
    fake = Fake(files={"deck.json": deck_json})
    assert deck.deck_view("d1", fake.access())["template"] == name


@pytest.mark.parametrize("deck_json, name", [
    ('{"name": "Q3 review"}', "Q3 review"), ("{}", None), ('{"name": 3}', None), ('{"name": ""}', None),
    (json.dumps({"name": "x" * 1025}), None), ("not json", None),
])
def test_the_deck_says_its_name(deck_json: str, name: str | None) -> None:
    fake = Fake(files={"deck.json": deck_json})
    assert deck.deck_view("d1", fake.access())["name"] == name


def test_a_server_that_does_not_say_who_may_write_counts_a_readable_deck_as_writable() -> None:
    fake = Fake()
    assert deck.deck_view("d1", fake.access())["writable"] is True
    assert fake.opened == [("d1", False)]


def test_a_caller_who_may_write_is_checked_once() -> None:
    fake = Fake()
    asked: list[str] = []
    got = deck.deck_view("d1", fake.access(writable=lambda d: asked.append(d) or True))
    assert got["writable"] is True
    assert asked == ["d1"] and fake.opened == []


def test_a_caller_who_may_only_read_sees_the_deck_as_not_writable() -> None:
    fake = Fake()
    got = deck.deck_view("d1", fake.access(writable=lambda d: False))
    assert got["writable"] is False and got["outline_text"] == OUTLINE
    assert fake.opened == [("d1", False)]


def test_a_deck_the_caller_may_neither_write_nor_read_is_refused_before_it_is_read() -> None:
    fake = Fake()
    with pytest.raises(ValueError, match="No deck at nope"):
        deck.deck_view("nope", fake.access(writable=lambda d: False))
    assert fake.opened == [("nope", False)] and fake.text_reads == []


def test_a_deck_without_an_art_direction_has_none_to_show() -> None:
    fake = Fake()
    assert deck.art_direction("d1", fake.access()) == {"available": False, "stamp": None}
    assert deck.ART_DIRECTION not in fake.text_reads
    # One the server lists and then cannot read (taken away in between) is none as well.
    assert deck.art_direction("d1", fake.access(art_direction=lambda d: "s")) == {"available": False, "stamp": None}


def test_a_server_that_gives_no_stamp_has_no_art_direction() -> None:
    fake = Fake()
    fake.files[deck.ART_DIRECTION] = STYLE
    kw = {name: getattr(fake.access(), name) for name in
          ("open", "read_text", "slide_slugs", "previews", "read_preview", "submit_review")}
    bare = deck.DeckAccess(**kw)
    assert deck.deck_view("d1", bare)["art_direction"] is None
    assert deck.art_direction("d1", bare) == {"available": False, "stamp": None}


@pytest.mark.parametrize("value", ["nope", "", None, 3, "a\x00b", "x" * 1025])
def test_the_art_direction_of_a_deck_the_caller_may_not_read_is_not_read(value) -> None:
    fake = Fake()
    fake.files[deck.ART_DIRECTION] = STYLE
    with pytest.raises(ValueError):
        deck.art_direction(value, fake.access())
    assert fake.text_reads == []
    assert fake.opened == ([("nope", False)] if value == "nope" else [])


# --- slide_preview -----------------------------------------------------------------------


@pytest.mark.parametrize("slug", ["../x", "", "A", None, "a/b"])
def test_slide_preview_refuses_a_bad_slug(slug) -> None:
    with pytest.raises(ValueError):
        deck.slide_preview("d1", slug, Fake().access())


def test_slide_preview_is_a_downscaled_jpeg() -> None:
    got = deck.slide_preview("d1", "cover", Fake().access())
    assert got["available"] and got["kind"] == "image" and got["mimeType"] == "image/jpeg"
    assert got["stamp"] == "stamp-cover"
    img = Image.open(io.BytesIO(base64.b64decode(got["data"])))
    assert img.format == "JPEG" and img.size == (1280, 720)


def test_slide_preview_flattens_transparency() -> None:
    fake = Fake()
    fake.images["cover"] = _png(100, 50, "RGBA")
    got = deck.slide_preview("d1", "cover", fake.access())
    img = Image.open(io.BytesIO(base64.b64decode(got["data"])))
    assert img.size == (100, 50) and img.getpixel((5, 5))[0] > 240


def test_slide_preview_without_an_image_or_with_garbage() -> None:
    fake = Fake()
    assert deck.slide_preview("d1", "why", fake.access()) == {"slug": "why", "available": False}
    fake.images["cover"] = b"not an image"
    assert deck.slide_preview("d1", "cover", fake.access()) == {"slug": "cover", "available": False}


# --- slide_preview: the compose SVG ------------------------------------------------------

_DATA_IMAGE = re.compile(r"data:image/[a-z0-9.+-]+;base64,[A-Za-z0-9+/=]+")
_BASE64_RUN = re.compile(r"[A-Za-z0-9+/=]{300,}")


def test_slide_preview_is_the_compose_svg() -> None:
    fake = Fake()
    fake.use_fixture()
    files = compose_files()
    for slug in SLUGS:
        got = deck.slide_preview("d1", slug, fake.access())
        compose = json.loads(files[f"{slug}_100.json"])
        assert got["kind"] == "svg" and got["available"] and got["stamp"] == f"decks/d1/compose/{slug}_100.json"
        assert got["viewBox"] == "0 0 33867 19050" == compose["viewBox"]
        assert got["bgFill"] == compose["bgFill"] and got["bgSvg"] == compose["bgSvg"]
        assert got["components"] == [c["svg"] for c in compose["components"]]
        assert "mimeType" not in got and "data" not in got
    points = deck.slide_preview("d1", "points", fake.access())
    assert f'id="{BULLET}"' in points["defs"] and UNUSED_BULLET not in points["defs"]
    assert "Master_Slide" not in points["defs"]
    assert deck.slide_preview("d1", "cover", fake.access())["defs"] == ""


def test_the_svg_preview_says_what_each_component_is() -> None:
    fake = Fake()
    fake.use_fixture()
    files = compose_files()
    for slug in SLUGS:
        got = deck.slide_preview("d1", slug, fake.access())
        components = json.loads(files[f"{slug}_100.json"])["components"]
        assert len(got["detail"]) == len(got["components"]) == len(components)
        assert got["detail"] == [
            {"class": c["class"], "bbox": c["bbox"], "changed": c["changed"], "chars": len(c["text"])}
            for c in components
        ]
    cover = deck.slide_preview("d1", "cover", fake.access())["detail"]
    assert cover[0] == {"class": "com.sun.star.drawing.CustomShape",
                        "bbox": {"x": 1693.0, "y": 5000.0, "w": 20000.0, "h": 3000.0},
                        "changed": True, "chars": len("Compose preview fixture")}
    assert all(set(d) == {"class", "bbox", "changed", "chars"} for d in cover)  # the text is not sent twice


@pytest.mark.parametrize("spoil", [
    {"class": 3}, {"changed": "yes"}, {"changed": None}, {"text": None}, {"bbox": [0, 0, 1, 1]},
    {"bbox": {"x": 0, "y": 0, "w": 1}}, {"bbox": {"x": 0, "y": 0, "w": 1, "h": "1"}},
    {"bbox": {"x": 0, "y": 0, "w": 1, "h": True}}, {"bbox": {"x": 0, "y": 0, "w": 1, "h": float("nan")}},
    {"bbox": {"x": 10**400, "y": 0, "w": 1, "h": 1}},  # an integer no float holds
])
def test_a_component_of_another_shape_leaves_the_slide_without_detail(spoil) -> None:
    fake = Fake()
    fake.use_fixture()
    stamp = fake.compose["cover"]
    payload = json.loads(fake.compose_data[stamp])
    payload["components"][-1].update(spoil)
    fake.compose_data[stamp] = json.dumps(payload).encode("utf-8")
    got = deck.slide_preview("d1", "cover", fake.access())
    assert got["kind"] == "svg" and "detail" not in got
    assert got["components"] == [c["svg"] for c in payload["components"]]  # the picture is as before


def test_a_component_without_a_box_keeps_its_place_in_the_detail() -> None:
    fake = Fake()
    fake.use_fixture()
    stamp = fake.compose["cover"]
    payload = json.loads(fake.compose_data[stamp])
    payload["components"][0]["bbox"] = None
    fake.compose_data[stamp] = json.dumps(payload).encode("utf-8")
    got = deck.slide_preview("d1", "cover", fake.access())
    assert got["detail"][0]["bbox"] is None and len(got["detail"]) == len(got["components"])


def test_the_svg_payload_carries_no_base64_outside_its_embedded_images() -> None:
    fake = Fake()
    fake.use_fixture()
    defs = json.loads(compose_files()["defs_100.json"])["defs"]
    assert _BASE64_RUN.search(defs)  # the master page's image: the deck's defs do carry one
    images = 0
    for slug in SLUGS:
        text = json.dumps(deck.slide_preview("d1", slug, fake.access()), ensure_ascii=False)
        images += len(_DATA_IMAGE.findall(text))
        assert not _BASE64_RUN.search(_DATA_IMAGE.sub("", text)), slug
        assert MASTER_IMAGE_ID in text  # the layout's picture, drawn over the slide's own fill
    assert images == 3  # the master's picture on each slide, and the cover's own image


def test_deck_view_lists_the_compose_stamp() -> None:
    fake = Fake()
    fake.use_fixture()
    fake.compose["why"] = fake.compose.pop("cover")
    got = deck.deck_view("d1", fake.access())
    assert [(s["slug"], s["preview"]) for s in got["slides"]] == [
        ("cover", "stamp-cover"), ("why", "decks/d1/compose/cover_100.json"), ("ask", None)]
    assert got["preview_environment"] is None  # every built slide has a preview
    assert fake.compose_reads == []  # listing only; the payloads are read per slide


@pytest.mark.parametrize("payload", [
    b"not json", b"[1]", json.dumps({"version": 2, "viewBox": "0 0 1 1", "bgFill": "#000", "bgSvg": None,
                                     "components": [{"svg": "<g/>"}]}).encode(),
    json.dumps({"version": 1, "viewBox": "0 0 1 1", "bgFill": "#000", "bgSvg": None, "components": []}).encode(),
    json.dumps({"version": 1, "viewBox": "0 0 1 1", "bgFill": "#000", "bgSvg": None, "components": [{"svg": 3}]}).encode(),
    json.dumps({"version": 1, "viewBox": "0 0 1 1", "bgFill": "#000", "bgSvg": None,
                "components": [{"svg": "<g/>" * (deck.MAX_SVG_CHARS // 4 + 1)}]}).encode(),
    b" " * (deck.MAX_COMPOSE_BYTES + 1),
])
def test_an_unusable_compose_payload_falls_back_to_the_jpeg(payload) -> None:
    fake = Fake()
    fake.compose = {"cover": "c"}
    fake.compose_data = {"c": payload}
    got = deck.slide_preview("d1", "cover", fake.access())
    assert got["kind"] == "image" and got["stamp"] == "stamp-cover"


def test_a_missing_defs_payload_still_draws_the_slide() -> None:
    fake = Fake()
    fake.use_fixture()
    del fake.compose["defs"]
    got = deck.slide_preview("d1", "points", fake.access())
    assert got["kind"] == "svg" and got["defs"] == ""


def test_an_html_deck_and_the_defs_slug_use_no_compose() -> None:
    fake = Fake()
    fake.use_fixture()
    fake.compose["defs"] = fake.compose["cover"]
    fake.images["defs"] = _png(10, 10)
    assert deck.slide_preview("d1", "defs", fake.access())["kind"] == "image"
    fake.files["deck.json"] = json.dumps({**_deck_json(), "outputFormat": "html"})
    assert deck.slide_preview("d1", "cover", fake.access())["kind"] == "image"
    assert deck.deck_view("d1", fake.access())["slides"][0]["preview"] == "stamp-cover"


# --- HTML blocks -------------------------------------------------------------------------

_GAUGE = "<!doctype html><p>é 日本語 🎛</p><script>var a = 1;</script>".encode("utf-8")
_DIAL = b"<!doctype html><p>dial</p>"


def test_the_preview_of_a_slide_with_blocks_says_where_they_are() -> None:
    fake = Fake()
    fake.use_fixture()
    assert "blocks" not in deck.slide_preview("d1", "cover", fake.access())
    left = {"x": 0, "y": 0.5, "width": 1, "height": 0.25}
    stamp = fake.with_blocks("cover", [_GAUGE, _DIAL], [BOX, {**left, "poster": "ignored"}])
    got = deck.slide_preview("d1", "cover", fake.access())
    assert got["kind"] == "svg" and got["stamp"] == stamp
    assert got["blocks"] == [BOX, left]
    # The preview carries no document: one with a chart library in it is over a megabyte.
    assert fake.block_reads == [] and "html" not in json.dumps(got["blocks"])


@pytest.mark.parametrize("boxes", [
    {"x": 0, "y": 0, "width": 1, "height": 1}, "blocks", [BOX, "box"], [{**BOX, "x": "0.25"}],
    [{**BOX, "width": 1.2}], [{**BOX, "y": -0.1}], [{**BOX, "x": True}], [{"x": 0, "y": 0, "width": 1}],
    [{**BOX, "height": float("nan")}],
])
def test_a_list_that_is_not_one_of_boxes_is_no_blocks(boxes) -> None:
    """One bad box and the slide keeps all its pictures: box i and document i are one block,
    so a list that lost an entry would run each document in its neighbour's box."""
    fake = Fake()
    fake.with_blocks("cover", [_GAUGE], boxes)
    assert "blocks" not in deck.slide_preview("d1", "cover", fake.access())
    got = deck.slide_blocks("d1", "cover", fake.access())
    assert got["blocks"] == [] and fake.block_asks == [] and fake.block_reads == []


def test_slide_blocks_are_the_documents_with_their_boxes_and_checks() -> None:
    import zlib

    fake = Fake()
    left = {"x": 0, "y": 0.5, "width": 1, "height": 0.25}
    stamp = fake.with_blocks("cover", [_GAUGE, _DIAL], [BOX, left])
    got = deck.slide_blocks("d1", "cover", fake.access())
    assert got == {"slug": "cover", "stamp": stamp, "blocks": [
        {**BOX, "html": _GAUGE.decode("utf-8"), "check": zlib.crc32(_GAUGE)},
        {**left, "html": _DIAL.decode("utf-8"), "check": zlib.crc32(_DIAL)},
    ]}
    # Read for viewing, and the documents asked for are that payload's.
    assert fake.opened == [("d1", False)]
    assert fake.block_asks == [("cover", stamp)]
    assert fake.block_reads == fake.blocks["cover"]
    assert got["stamp"] == deck.slide_preview("d1", "cover", fake.access())["stamp"]


def test_a_slide_without_blocks_reads_no_document() -> None:
    fake = Fake()
    fake.use_fixture()
    got = deck.slide_blocks("d1", "cover", fake.access())
    assert got == {"slug": "cover", "stamp": fake.compose["cover"], "blocks": []}
    assert fake.block_asks == [] and fake.block_reads == []
    # A slide that was never composed has no stamp to match a preview with.
    assert deck.slide_blocks("d1", "why", fake.access()) == {"slug": "why", "stamp": None, "blocks": []}


def test_an_html_deck_and_the_defs_slug_have_no_blocks() -> None:
    fake = Fake()
    fake.with_blocks("cover", [_GAUGE])
    fake.with_blocks("defs", [_GAUGE])
    assert deck.slide_blocks("d1", "defs", fake.access()) == {"slug": "defs", "stamp": None, "blocks": []}
    fake.files["deck.json"] = json.dumps({**_deck_json(), "outputFormat": "html"})
    assert deck.slide_blocks("d1", "cover", fake.access()) == {"slug": "cover", "stamp": None, "blocks": []}
    assert fake.block_reads == []


@pytest.mark.parametrize("spoil", ["one document short", "one document over", "a document that is not there",
                                   "an empty document", "a document that is not UTF-8"])
def test_documents_that_are_not_the_payloads_leave_the_slide_its_pictures(spoil) -> None:
    """All of a slide's blocks or none: the stamp still comes back, so the view can tell
    "no documents for this picture" from "another picture"."""
    fake = Fake()
    stamp = fake.with_blocks("cover", [_GAUGE, _DIAL])
    names = fake.blocks["cover"]
    if spoil == "one document short":
        names.pop()
    elif spoil == "one document over":
        names.append("html/d1/block/cover_100_2.html")
        fake.block_data[names[-1]] = _DIAL
    elif spoil == "a document that is not there":
        del fake.block_data[names[1]]
    elif spoil == "an empty document":
        fake.block_data[names[1]] = b""
    else:
        fake.block_data[names[1]] = b"\xff\xfe<p>"
    assert deck.slide_blocks("d1", "cover", fake.access()) == {"slug": "cover", "stamp": stamp, "blocks": []}


def test_documents_larger_than_the_limit_together_are_not_sent(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = Fake()
    fake.with_blocks("cover", [_GAUGE, _DIAL])
    monkeypatch.setattr(deck, "MAX_BLOCK_BYTES", len(_GAUGE) + len(_DIAL))
    assert len(deck.slide_blocks("d1", "cover", fake.access())["blocks"]) == 2
    monkeypatch.setattr(deck, "MAX_BLOCK_BYTES", len(_GAUGE) + len(_DIAL) - 1)
    assert deck.slide_blocks("d1", "cover", fake.access())["blocks"] == []
    # The second document is past the limit by itself here, and the first is not kept.
    monkeypatch.setattr(deck, "MAX_BLOCK_BYTES", len(_GAUGE))
    assert deck.slide_blocks("d1", "cover", fake.access())["blocks"] == []


def test_the_limit_holds_a_slide_of_blocks_with_a_chart_library() -> None:
    """The bundled echarts is 1.1 MB in a block and d3 280 KB: a slide of three charts is sent."""
    from sdpm.config import VENDOR_DIR

    echarts = (VENDOR_DIR / "echarts" / "echarts.min.js").stat().st_size
    assert 3 * (echarts + 50_000) <= deck.MAX_BLOCK_BYTES


@pytest.mark.parametrize("slug", ["", "Bad Slug", "../x", None, 3])
def test_slide_blocks_refuses_a_bad_slug(slug) -> None:
    with pytest.raises(ValueError, match="slug"):
        deck.slide_blocks("d1", slug, Fake().access())


def test_slide_blocks_of_an_unknown_deck_raise() -> None:
    with pytest.raises(ValueError, match="No deck"):
        deck.slide_blocks("nope", "cover", Fake().access())


def test_a_server_that_stores_no_blocks_has_none() -> None:
    """The defaults of ``DeckAccess``: a server that passes neither reader in."""
    fake = Fake()
    stamp = fake.with_blocks("cover", [_GAUGE])
    kw = {name: getattr(fake.access(), name) for name in
          ("open", "read_text", "slide_slugs", "previews", "read_preview", "submit_review", "compose", "read_compose")}
    access = deck.DeckAccess(**kw)
    assert deck.slide_blocks("d1", "cover", access) == {"slug": "cover", "stamp": stamp, "blocks": []}
    assert deck.slide_preview("d1", "cover", access)["blocks"] == [BOX]


# --- outline_edit ------------------------------------------------------------------------


def test_outline_edit_is_a_diff_and_writes_nothing() -> None:
    fake = Fake()
    base = "".join(f"- [s{i}] line {i}\n" for i in range(20)) + "- [a] old\n"
    fake.files["specs/outline.md"] = base
    got = deck.outline_edit("d1", base, base.replace("- [a] old", "- [a] new"), fake.access())
    assert "```diff\n--- a/specs/outline.md\n+++ b/specs/outline.md\n" in got["message"]
    assert "\n-- [a] old\n+- [a] new\n" in got["message"]
    assert "check_specs" in got["message"] and "changed after" not in got["message"]
    assert (got["added"], got["deleted"]) == (1, 1)
    assert fake.files["specs/outline.md"] == base
    assert fake.opened == [("d1", False)]


def test_outline_edit_sends_the_whole_text_when_it_is_shorter() -> None:
    fake = Fake()
    base = "- [a] one\n- [b] two\n"
    text = "- [a] ```code``` here\n"
    got = deck.outline_edit("d1", base, text, fake.access())
    assert "Write this text to specs/outline.md" in got["message"]
    assert "````markdown\n- [a] ```code``` here\n````" in got["message"]


def test_outline_edit_says_when_the_file_changed_meanwhile() -> None:
    fake = Fake()
    base = "".join(f"- [s{i}] line {i}\n" for i in range(20))
    fake.files["specs/outline.md"] = base + "- [late] added by the agent\n"
    got = deck.outline_edit("d1", base, base.replace("line 3", "line three"), fake.access())
    assert got["message"].endswith("the diff is against the version I saw.")
    short = deck.outline_edit("d1", "- [a] x\n", "- [a] y\n", fake.access())
    assert short["message"].endswith("my text replaces the version I saw.")


@pytest.mark.parametrize(("base", "text"), [
    ("same", "same"),
    ("- [a] x\r\n- [b] y\r\n", "- [a] x\n- [b] y\n"),
    ("- [a] x\n", "- [a] x"),
    (None, "x"),
    ("x", 3),
    ("x", "y" * (deck.MAX_TEXT + 1)),
])
def test_outline_edit_refuses_no_change_or_bad_text(base, text) -> None:
    with pytest.raises(ValueError):
        deck.outline_edit("d1", base, text, Fake().access())


def test_outline_edit_of_a_crlf_outline_diffs_only_the_edit() -> None:
    fake = Fake()
    base = "".join(f"- [s{i}] line {i}\r\n" for i in range(20))
    fake.files["specs/outline.md"] = base
    text = base.replace("\r\n", "\n").replace("line 3", "line three")
    got = deck.outline_edit("d1", base, text, fake.access())
    assert (got["added"], got["deleted"]) == (1, 1)
    assert "\n-- [s3] line 3\n+- [s3] line three\n" in got["message"]
    assert "changed after" not in got["message"]


# --- save_outline ------------------------------------------------------------------------


def _saving(fake: Fake, **over) -> tuple[deck.DeckAccess, list[tuple[str, bytes]]]:
    """An access that writes the outline into ``fake.files``, and the writes it was asked for."""
    written: list[tuple[str, bytes]] = []

    def write(deck_id: str, data: bytes) -> None:
        written.append((deck_id, data))
        fake.files["specs/outline.md"] = data.decode("utf-8")

    return fake.access(**{"write_outline": write, **over}), written


def test_save_outline_writes_the_text_as_it_is_after_opening_for_writing() -> None:
    fake = Fake()
    access, written = _saving(fake)
    text = OUTLINE.replace("The ask", "The ask, 率直に") + "- [crlf] kept\r\n"
    got = deck.save_outline("d1", OUTLINE, text, access)
    assert got == {"bytes": len(text.encode("utf-8")), "replaced": False}
    assert written == [("d1", text.encode("utf-8"))]
    assert fake.opened == [("d1", True)]
    assert fake.text_reads == ["specs/outline.md"]  # only the outline is read, to compare with base


def test_save_outline_says_when_the_file_was_no_longer_what_the_view_loaded() -> None:
    fake = Fake()
    access, written = _saving(fake)
    fake.files["specs/outline.md"] = OUTLINE + "- [late] added by the agent\n"
    got = deck.save_outline("d1", OUTLINE, "- [a] mine\n", access)
    assert got == {"bytes": 11, "replaced": True}
    assert written == [("d1", b"- [a] mine\n")]  # written all the same, as the Web UI writes it


def test_save_outline_of_a_deck_without_an_outline() -> None:
    fake = Fake(files={"deck.json": "{}"})
    access, written = _saving(fake)
    assert deck.save_outline("d1", "", "- [a] first\n", access)["replaced"] is False
    assert deck.save_outline("d1", "", "- [a] second\n", access)["replaced"] is True
    assert [data for _, data in written] == [b"- [a] first\n", b"- [a] second\n"]


def test_save_outline_takes_text_up_to_the_limit_in_bytes() -> None:
    fake = Fake()
    access, written = _saving(fake)
    text = "あ" * (deck.MAX_OUTLINE_BYTES // 3) + "x"
    assert len(text.encode("utf-8")) == deck.MAX_OUTLINE_BYTES
    assert deck.save_outline("d1", OUTLINE, text, access)["bytes"] == deck.MAX_OUTLINE_BYTES
    assert len(written) == 1


#: A bad argument of save_outline, and the words of the refusal that is that check's own.
_BAD_OUTLINE_ARGUMENTS = [
    ({"text": None}, "text must be a string"),
    ({"text": 3}, "text must be a string"),
    ({"text": ["- [a] b"]}, "text must be a string"),
    ({"text": b"- [a] b"}, "text must be a string"),
    ({"text": ""}, "text must not be empty"),
    ({"text": "- [a] b\x00"}, "text must not contain NUL bytes"),
    ({"text": "x" * (deck.MAX_OUTLINE_BYTES + 1)}, f"text exceeds {deck.MAX_OUTLINE_BYTES} bytes"),
    # Fewer characters than the limit, more bytes: the limit counts UTF-8.
    ({"text": "あ" * (deck.MAX_OUTLINE_BYTES // 3 + 1)}, f"text exceeds {deck.MAX_OUTLINE_BYTES} bytes"),
    ({"text": "- [a] \ud800"}, "text must be text that UTF-8 can encode"),
    ({"base": None}, "base must be a string"),
    ({"base": 3}, "base must be a string"),
    ({"base": "x" * (deck.MAX_OUTLINE_BYTES + 1)}, f"base exceeds {deck.MAX_OUTLINE_BYTES} bytes"),
    ({"base": "\ud800"}, "base must be text that UTF-8 can encode"),
    ({"deck_id": ""}, "deck_id must be a deck id"),
    ({"deck_id": "a\x00b"}, "deck_id must be a deck id"),
    ({"deck_id": "x" * 1025}, "deck_id must be a deck id"),
    ({"deck_id": None}, "deck_id must be a deck id"),
]


@pytest.mark.parametrize(("bad", "refusal"), _BAD_OUTLINE_ARGUMENTS)
def test_save_outline_refuses_a_bad_argument_before_it_opens_the_deck(bad, refusal) -> None:
    fake = Fake()
    access, written = _saving(fake)
    arguments = {"deck_id": "d1", "base": OUTLINE, "text": "- [a] b\n", **bad}
    with pytest.raises(ValueError, match=re.escape(refusal)) as refused:
        deck.save_outline(arguments["deck_id"], arguments["base"], arguments["text"], access)
    assert written == [] and fake.opened == [] and fake.text_reads == []
    assert fake.files["specs/outline.md"] == OUTLINE
    # The refusal names the argument and repeats none of it.
    assert "[a]" not in str(refused.value) and "xxxx" not in str(refused.value)


def test_save_outline_is_refused_to_a_caller_who_may_only_read() -> None:
    fake = Fake()

    def open_(deck_id: str, write: bool) -> None:
        fake.opened.append((deck_id, write))
        if write:
            raise ValueError("Access denied: Role 'viewer' cannot perform 'edit_slide' on deck 'd1'")

    access, written = _saving(fake, open=open_)
    assert deck.deck_view("d1", access)["outline_text"] == OUTLINE  # the same caller reads the deck
    fake.opened.clear()
    fake.text_reads.clear()
    with pytest.raises(ValueError, match="Access denied: Role 'viewer' cannot perform 'edit_slide'"):
        deck.save_outline("d1", OUTLINE, "- [a] mine\n", access)
    assert fake.opened == [("d1", True)]
    assert written == [] and fake.text_reads == [] and fake.files["specs/outline.md"] == OUTLINE


def test_save_outline_of_an_unknown_deck_writes_nothing() -> None:
    fake = Fake()
    access, written = _saving(fake)
    with pytest.raises(ValueError, match="No deck at nope"):
        deck.save_outline("nope", "", "- [a] mine\n", access)
    assert written == [] and fake.text_reads == []


def test_a_server_that_does_not_save_the_outline_says_so() -> None:
    fake = Fake()
    with pytest.raises(ValueError, match="this server does not save the outline"):
        deck.save_outline("d1", OUTLINE, "- [a] mine\n", fake.access())
    assert fake.opened == [("d1", True)]  # asked only of a caller who may write
    assert fake.text_reads == [] and fake.files["specs/outline.md"] == OUTLINE


def test_save_outline_checks_no_format() -> None:
    fake = Fake()
    access, written = _saving(fake)
    deck.save_outline("d1", OUTLINE, "not an outline at all", access)
    assert written == [("d1", b"not an outline at all")]
    assert deck.deck_view("d1", access)["check"]["ok"] is False  # the next read of the deck reports it


# --- submit_review -----------------------------------------------------------------------


def test_submit_review_opens_for_writing_and_passes_the_body_on() -> None:
    fake = Fake()
    body = {"note": "n", "comments": []}
    assert deck.submit_review("d1", body, fake.access()) == {"id": "r", "message": "m"}
    assert fake.opened == [("d1", True)]
    assert fake.reviews == [("d1", body)]


@pytest.mark.parametrize("review", [None, [], "x"])
def test_submit_review_needs_an_object(review) -> None:
    fake = Fake()
    with pytest.raises(ValueError):
        deck.submit_review("d1", review, fake.access())
    assert fake.opened == []


# --- open --------------------------------------------------------------------------------


def _opener(paths: dict[str, Path | None]) -> tuple[dict, list[Path]]:
    """``locate`` over ``paths`` (target → path) and a ``launch`` that records what it opens."""
    launched: list[Path] = []
    return {"locate": lambda d, target: paths.get(target), "launch": launched.append}, launched


def test_a_server_without_locate_and_launch_offers_no_open() -> None:
    fake = Fake()
    assert deck.deck_view("d1", fake.access())["open"] is None
    only_locate, _ = _opener({"folder": Path("/decks/d1")})
    del only_locate["launch"]
    assert deck.deck_view("d1", fake.access(**only_locate))["open"] is None
    with pytest.raises(ValueError, match="does not open files"):
        deck.open_target("d1", "folder", fake.access())
    assert fake.opened == [("d1", False), ("d1", False)]


def test_deck_view_says_which_targets_open() -> None:
    fake = Fake()
    over, launched = _opener({"file": Path("/decks/d1/output.pptx"), "folder": Path("/decks/d1")})
    assert deck.deck_view("d1", fake.access(**over))["open"] == {"file": True, "folder": True}
    over, _ = _opener({"folder": Path("/decks/d1")})
    assert deck.deck_view("d1", fake.access(**over))["open"] == {"file": False, "folder": True}
    assert launched == []


@pytest.mark.parametrize(("target", "path"), [
    ("file", Path("/decks/d1/output.pptx")), ("folder", Path("/decks/d1")),
])
def test_open_launches_what_the_server_locates(target, path) -> None:
    fake = Fake()
    over, launched = _opener({"file": Path("/decks/d1/output.pptx"), "folder": Path("/decks/d1")})
    assert deck.open_target("d1", target, fake.access(**over)) == {"target": target, "name": path.name}
    assert launched == [path]
    assert fake.opened == [("d1", False)]


def test_open_without_a_built_file_launches_nothing() -> None:
    fake = Fake()
    over, launched = _opener({"folder": Path("/decks/d1")})
    with pytest.raises(ValueError, match="no built file yet"):
        deck.open_target("d1", "file", fake.access(**over))
    assert launched == []


@pytest.mark.parametrize(("deck_id", "target"), [("d1", "deck.json"), ("d1", None), ("d1", "../x"), ("nope", "file")])
def test_open_refuses_a_bad_target_or_deck(deck_id, target) -> None:
    fake = Fake()
    over, launched = _opener({"file": Path("/decks/d1/output.pptx"), "folder": Path("/decks/d1")})
    with pytest.raises(ValueError):
        deck.open_target(deck_id, target, fake.access(**over))
    assert launched == []


@pytest.mark.parametrize("deck_json", [
    {}, None, [1], {"slideSize": "big"},
    {"slideSize": {"width": 1280, "height": 720}},
    {"slideSize": {"width": 1280.7, "height": 720.2}},
    {"slideSize": {"height": 720}},
    {"slideSize": {"width": True, "height": 0}},
    {"slideSize": {"width": float("nan"), "height": float("inf")}},
])
def test_slide_size_matches_the_review_contract(deck_json) -> None:
    assert deck._slide_size(deck_json) == slide_size_of(deck_json)


# --- styles / templates ------------------------------------------------------------------


def test_the_listings_carry_three_fields_of_each_entry() -> None:
    listing = {"styles": [
        {"name": "report", "description": "A report", "source": "builtin", "cover": "<html>big</html>"},
        {"name": "mine", "description": "Mine", "source": "user", "path": "/home/me/styles/mine.html"},
        {"name": "odd", "description": None, "source": "elsewhere"},
        {"name": 3},
        "not an entry",
    ], "other": 1}
    assert gallery.styles_listing(listing) == {"styles": [
        {"name": "report", "description": "A report", "source": "builtin"},
        {"name": "mine", "description": "Mine", "source": "user"},
        {"name": "odd", "description": "", "source": "builtin"},
        {"name": "", "description": "", "source": "builtin"},
    ]}
    templates = {"templates": [{"name": "blank-dark", "source": "builtin", "description": "Dark",
                               "fonts": {"halfwidth": "Amazon Ember"}, "layout_count": 12}]}
    assert gallery.templates_listing(templates) == {"templates": [
        {"name": "blank-dark", "description": "Dark", "source": "builtin"}]}


@pytest.mark.parametrize("listing", [None, [], "styles", {}, {"styles": None}, {"styles": {"name": "x"}}])
def test_a_listing_of_another_shape_is_an_empty_one(listing) -> None:
    assert gallery.styles_listing(listing) == {"styles": []}
    assert gallery.templates_listing(listing) == {"templates": []}
