# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""What the fake host serves and answers the deck viewer.

The answers are what the viewer's own operations really return (``deck.deck_view``,
``deck.slide_preview``, ``deck.slide_blocks``), built over the dict-backed deck of
``test_mcp_apps_deck``, so the browser tests measure the view against the tools' payloads.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
from compose_fixture import compose_files
from test_mcp_apps_deck import Fake

from sdpm.tools import apps
from sdpm.tools.apps import deck

# --- which document the deck viewer's tests are served -----------------------------------------

#: The generated deck viewer still draws ``PendingSurface`` (``mcpViews.deckViewer.pending.notice``)
#: until the real surface is merged in; the tests pointed at it wait for that.
SURFACE_PENDING = "Its tabs are not here yet." in apps.view_html(apps.DECK_VIEWER, built=True)
needs_surface = pytest.mark.skipif(
    SURFACE_PENDING, reason="the generated deck viewer still draws its placeholder (design PR 7, Part 3)")


def served(name: str) -> str:
    """The document a view's tests mount: the generated one for the deck viewer."""
    return apps.view_html(name, built=True) if name == apps.DECK_VIEWER else apps.view_html(name)


#: Both views, for a test that runs over each; ids stay ``deck-viewer`` / ``style-gallery``.
VIEWS = [pytest.param(apps.DECK_VIEWER, marks=needs_surface, id=apps.DECK_VIEWER), apps.GALLERY]


# --- a deck of slides drawn at a given box (the deck viewer's tests) ---------------------------

# 51409 × 27861 is a real template's slide box as LibreOffice writes it into a compose payload:
# 1.845 wide, what an 18,507,075 × 10,029,825 EMU template measures. 33867 × 19050 is the 16:9
# one the compose fixture ships. 1280 × 720 is the size the fake deck.json declares.
WIDE_BOX = "0 0 51409 27861"
SIXTEEN_NINE_BOX = "0 0 33867 19050"
WIDE_RATIO = 51409 / 27861
DECLARED_RATIO = 1280 / 720


def deck_json(declare_size: bool) -> dict:
    out = {"template": "blank-dark", "fonts": {"fullwidth": "Noto Sans JP", "halfwidth": "Amazon Ember"},
           "defaultTextColor": "#A1B2C3"}
    if declare_size:
        out["slideSize"] = {"width": 1280, "height": 720, "ptPerPx": 0.75}
    return out


def payloads(view_box: str, slugs: list[str], *, declare_size: bool = False,
             outline: str | None = None, brief: str = "Brief line\n",
             made: list[str] | None = None, revision: int = 100) -> tuple[dict, dict]:
    """``(deck payload, preview payload per slug)`` for a deck of ``slugs`` drawn at ``view_box``.

    ``outline`` and ``brief`` are the deck's own specs where a test needs particular writing
    in them; by default each slide is one line and the brief is one. ``made`` are the slides
    composed so far (all of them by default): the others are in the outline and nowhere else.
    ``revision`` numbers the build the slides came from: another one is the slides made again.
    """
    if outline is None:
        outline = "# Deck\n" + "".join(f"- [{slug}] Slide {slug}\n" for slug in slugs)
    fake = Fake(files={"deck.json": json.dumps(deck_json(declare_size)),
                       "specs/brief.md": brief, "specs/outline.md": outline})
    made = slugs if made is None else made
    fake.built = set(made)
    fake.images = {}
    source = {name.rsplit("_", 1)[0]: data for name, data in compose_files().items()}
    for index, slug in enumerate(["defs", *slugs]):
        if slug != "defs" and slug not in made:
            continue
        payload = json.loads(source["defs" if slug == "defs" else "cover"])
        if "viewBox" in payload:
            payload["viewBox"] = view_box
        stamp = f"decks/d1/compose/{slug}_{revision + index}.json"
        fake.compose[slug] = stamp
        fake.compose_data[stamp] = json.dumps(payload).encode("utf-8")
    access = fake.access()
    return deck.deck_view("d1", access), {slug: deck.slide_preview("d1", slug, access) for slug in made}


def answers(view: dict, previews: dict) -> dict:
    return {"deck": view, **{f"slide_preview:{slug}": p for slug, p in previews.items()}}


def apps_wide_min() -> int:
    """bridge.WIDE_MIN, read from the file: the width from which the strip is a rail."""
    found = re.search(r"bridge\.WIDE_MIN = (\d+);", (Path(apps.__file__).parent / "views" / "bridge.js").read_text())
    assert found
    return int(found.group(1))


# --- a deck whose slides carry HTML blocks (the blocks tests) -----------------------------------

BLOCK_SLUGS = ["cover", "gauge", "plain", "pair"]
#: The middle of the slide.
BOX = {"x": 0.25, "y": 0.25, "width": 0.5, "height": 0.5}
LEFT = {"x": 0.05, "y": 0.2, "width": 0.4, "height": 0.6}
RIGHT = {"x": 0.55, "y": 0.2, "width": 0.4, "height": 0.6}

#: How often a block of these tests says what it holds, in ms. No test may depend on it: a
#: browser may run a frame's timers as seldom as once a second, so what a block holds is
#: waited for (``Host.frame_said``, ``frame_speaks``, ``frame_silent``) and the tests pass
#: with 900 here as they do with 40.
SAYS_EVERY_MS = 40


def block(name: str, words: str = "") -> str:
    """A block that says what it holds, every ``SAYS_EVERY_MS``: a slider across it, when it
    began, and the keys it was given."""
    return (
        '<!doctype html><html><head><meta charset="utf-8"></head><body style="margin:0">'
        f"<p>{words}</p>"
        '<input type="range" min="1" max="10" value="4" style="position:absolute;left:10%;top:45%;width:80%;margin:0">'
        "<script>var began=Date.now()+Math.random(),keys=[];"
        "addEventListener('keydown',function(e){keys.push(e.key)});"
        "setInterval(function(){top.postMessage({said:" + json.dumps(name) + ","
        "value:document.querySelector('input').value,began:began,keys:keys,"
        f"words:document.querySelector('p').textContent}},'*')}},{SAYS_EVERY_MS});</script></body></html>"
    )


def block_answers(blocks: dict[str, list[tuple[dict, str]]] | None = None) -> dict:
    """What a host answers the view for a deck of ``BLOCK_SLUGS``, where ``blocks`` gives a slide
    its HTML blocks as ``(box, document)`` pairs. By default ``gauge`` has one block in the
    middle of the slide and ``pair`` two side by side."""
    if blocks is None:
        blocks = {"gauge": [(BOX, block("gauge"))], "pair": [(LEFT, block("left")), (RIGHT, block("right"))]}
    fake = Fake(files={
        "deck.json": json.dumps({"template": "blank-dark", "defaultTextColor": "#A1B2C3"}),
        "specs/brief.md": "Brief line\n",
        "specs/outline.md": "# Deck\n" + "".join(f"- [{slug}] Slide {slug}\n" for slug in BLOCK_SLUGS),
    })
    fake.built = set(BLOCK_SLUGS)
    fake.images = {}
    source = {name.rsplit("_", 1)[0]: data for name, data in compose_files().items()}
    documents: dict[str, bytes] = {}
    for index, slug in enumerate(["defs", *BLOCK_SLUGS]):
        payload = json.loads(source["defs" if slug == "defs" else "cover"])
        if slug in blocks:
            payload["blocks"] = [box for box, _ in blocks[slug]]
            documents.update({f"{slug}/{n}": html.encode("utf-8") for n, (_, html) in enumerate(blocks[slug])})
        stamp = f"decks/d1/compose/{slug}_{100 + index}.json"
        fake.compose[slug] = stamp
        fake.compose_data[stamp] = json.dumps(payload).encode("utf-8")
    access = fake.access(
        blocks=lambda d, slug, stamp: sorted(name for name in documents if name.startswith(slug + "/")),
        read_block=lambda d, name: documents.get(name),
    )
    out = {"deck": deck.deck_view("d1", access)}
    for slug in BLOCK_SLUGS:
        out[f"slide_preview:{slug}"] = deck.slide_preview("d1", slug, access)
        out[f"slide_blocks:{slug}"] = deck.slide_blocks("d1", slug, access)
    return out


# --- a deck with a real brief and outline (the Brief and Outline tabs' tests) ------------------

# A brief as a real one is written: headings, a list, a table, a quote and a link, and long
# enough that showing all of it would make the view taller than its slide.
SPEC_BRIEF = """# Brief — what this deck is for

## Purpose
The team has 30 minutes and wants to know what to do next. The first half draws the
outline of the product, then a demo, then where it sits beside the neighbouring service.

## Who is listening
- SAs who have not seen the product
- Account teams who have
  - and who will be asked about price

## What each slide owes
| slide | owes |
| --- | --- |
| cover | the question the deck answers |
| points | the three things that are new |

> Anything not on this list is answered from the appendix.

See the [first call deck](https://example.invalid/fcd) for the figures.

1. Say what it is
2. Show it
3. Say what to do

Covered to here.
"""

# An outline as sdpm writes one: a title, two paragraphs of how the deck was planned, then
# sections and slides, two of which carry their sub-items in full.
SPEC_OUTLINE = """AWS Context now that it is out

Written for the 30 minutes the team has, so the first half draws the product and the rest
places it beside the neighbouring service. Thirteen minutes of explanation, ten of demo.

Telling it as the difference from the preview was dropped: most of the room never saw the
preview, so the frame would cost more than it gives.

## The outline of the product

- [cover] What this is and why now
- [points] The three things that are new
  - body: One graph, open standards, reachable from any agent. Say the regions at the end.
  - visual: Three cards, as the next slide has them.
  - evidence: The brief's table of what is new.

## Where it sits

- [beside] Not a competitor, an entrance
  - body: A two-column table of the two services, five rows, with the same gap named once.
  - visual: Two columns, five rows.
  - evidence: The brief's section on the neighbouring service.
- [next] What to do on Monday
- [price] What it costs, on one meter
- [regions] Where it runs, and where it does not
- [asked] The three questions this always gets
- [close] The one thing to take away
"""

SPEC_SLUGS = ["cover", "points", "beside", "next", "price", "regions", "asked", "close"]
# Two slides carry their sub-items in full, which is where the chips come from.
CHIPS = SPEC_OUTLINE.count("\n  - ")


def specs(view_box: str = SIXTEEN_NINE_BOX, **kwargs) -> tuple[dict, dict]:
    """The deck these tests read: the brief and outline above, and a declared slide size so
    the check has no errors of its own to report."""
    return payloads(view_box, SPEC_SLUGS, declare_size=True, outline=SPEC_OUTLINE, brief=SPEC_BRIEF, **kwargs)
