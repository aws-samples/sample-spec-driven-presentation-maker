# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""The views' palette, in a real browser: the host's, the OS's, or the reader's choice.

Run by the browser job (``SDPM_TEST_BROWSER=1``); the colours are read off the rendered
document, so a fallback that never applies cannot pass.
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path

import deck_surface_dom as dom
import pytest

from deck_viewer_answers import VIEWS, SIXTEEN_NINE_BOX, served
from deck_viewer_answers import answers as _answers
from deck_viewer_answers import payloads as _payloads
from mcp_app_host import DARK, LIGHT, mounted

from sdpm.engine.html.browser import find_browser
from sdpm.tools import apps

real_browser = pytest.mark.skipif(
    os.environ.get("SDPM_TEST_BROWSER") != "1",
    reason="real-browser check: set SDPM_TEST_BROWSER=1 with Chrome or Edge installed")

_ENV_BROWSER = os.environ.get("SDPM_BROWSER")

# rgb() of the two hosts' background, and each view's own dark and light fallback, which
# are the Web UI's tokens (tokens.css, the default colour theme) and come back in the
# notation they are written in.
HOST_DARK = "rgb(13, 17, 23)"
HOST_LIGHT = "rgb(255, 255, 255)"
_TOKENS_CSS = Path(apps.__file__).resolve().parent / "views" / "tokens.css"


def _own(name: str) -> str:
    """The value tokens.css gives ``name`` (``--dark-background``)."""
    return re.search(rf"^\s*{re.escape(name)}:\s*(.+);$", _TOKENS_CSS.read_text(encoding="utf-8"), re.M).group(1)


OWN_DARK = _own("--dark-background")
OWN_LIGHT = _own("--light-background")
OWN_DARK_TEXT = _own("--dark-foreground")
OWN_LIGHT_TEXT = _own("--light-foreground")


@pytest.fixture
def use_browser(monkeypatch):
    """Undo conftest's SDPM_BROWSER=none. Fails (not skips) without a browser, so a CI run
    that lost its browser is red."""
    if _ENV_BROWSER:
        monkeypatch.setenv("SDPM_BROWSER", _ENV_BROWSER)
    else:
        monkeypatch.delenv("SDPM_BROWSER", raising=False)
    if find_browser() is None:
        pytest.fail("SDPM_TEST_BROWSER=1 but no Chrome or Edge found (set SDPM_BROWSER to its path)")


#: The view's own ground, by the name each view gives it: the gallery's base.css ``--bg``, the
#: surface's ``--background`` (host-theme.css).
BG = {apps.DECK_VIEWER: "--background", apps.GALLERY: "--bg"}
#: The element the host's safe-area insets pad: the gallery's ``#app``, the deck viewer's
#: ``#root`` (view.css).
PADDED = {apps.DECK_VIEWER: "#root", apps.GALLERY: "#app"}


def _choose_theme(host, view: str, value: str) -> str | None:
    """Choose a colour theme in the view's settings (the deck viewer's are in a panel)."""
    return dom.choose(host, "theme", value) if view == apps.DECK_VIEWER else host.choose("#theme", value)


def _chosen_theme(host, view: str) -> str | None:
    return dom.chosen(host, "theme") if view == apps.DECK_VIEWER else host.value("#theme")


@real_browser
@pytest.mark.parametrize("view", VIEWS)
def test_a_view_paints_in_the_hosts_palette(tmp_path: Path, use_browser, view) -> None:
    with mounted(served(view), tmp_path, theme="dark") as host:
        # --bg is the surface the view paints its own panels and fields with.
        assert host.token(BG[view]) == HOST_DARK
        assert host.style("body", "color") == f"rgb({_rgb(DARK['--color-text-primary'])})"
        # The frame's own scheme follows the host, so native controls match the surface.
        assert host.style(":root", "colorScheme") == "dark"


@real_browser
@pytest.mark.parametrize("view", VIEWS)
def test_a_view_follows_a_theme_change_under_it(tmp_path: Path, use_browser, view) -> None:
    with mounted(served(view), tmp_path, theme="dark") as host:
        assert host.token(BG[view]) == HOST_DARK
        host.context(theme="light", styles={"variables": LIGHT})
        assert host.wait('window.viewStyle(":root","colorScheme") === "light"'), \
            host.style(":root", "colorScheme")
        assert host.token(BG[view]) == HOST_LIGHT
        assert host.style("body", "color") == f"rgb({_rgb(LIGHT['--color-text-primary'])})"


@real_browser
@pytest.mark.parametrize("view", VIEWS)
def test_a_host_with_no_palette_leaves_the_scheme_to_its_theme(tmp_path: Path, use_browser, view) -> None:
    """Colours arrive all or nothing. With none, the view's own pair resolves against the
    theme the host still sent — not the light fallback."""
    with mounted(served(view), tmp_path, theme="dark", variables={}) as host:
        assert host.token(BG[view]) == OWN_DARK
        assert host.style("body", "color") == OWN_DARK_TEXT


@real_browser
@pytest.mark.parametrize("view", VIEWS)
def test_a_host_that_says_nothing_leaves_the_scheme_to_the_os(tmp_path: Path, use_browser, view) -> None:
    """No theme and no palette: the document keeps ``light dark``, so the OS decides. The
    test browser reports no dark preference, so the light half is what renders. The gallery
    says ``light dark`` on its root (base.css); the deck viewer in its document's
    ``<meta name="color-scheme">`` (template.html), and its root sets none of its own."""
    with mounted(served(view), tmp_path, theme="", variables={}) as host:
        if view == apps.DECK_VIEWER:
            meta = "frame.contentDocument.querySelector('meta[name=\"color-scheme\"]').content"
            assert host.eval(meta) == "light dark"
            assert host.style(":root", "colorScheme") == "normal"
        else:
            assert host.style(":root", "colorScheme") == "light dark"
        assert host.token(BG[view]) == OWN_LIGHT
        assert host.style("body", "color") == OWN_LIGHT_TEXT


@real_browser
@pytest.mark.parametrize("view", VIEWS)
def test_the_reader_chooses_dark_or_light_over_the_host(tmp_path: Path, use_browser, view) -> None:
    with mounted(served(view), tmp_path, theme="dark") as host:
        assert _chosen_theme(host, view) == "default"
        assert host.token(BG[view]) == HOST_DARK

        # Light inside a dark host: the host's dark colours must stop applying, or the
        # chosen scheme would paint light text on them.
        assert _choose_theme(host, view, "light") == "light"
        assert host.token(BG[view]) == OWN_LIGHT
        assert host.style("body", "color") == OWN_LIGHT_TEXT
        assert host.style(":root", "colorScheme") == "light"

        assert _choose_theme(host, view, "dark") == "dark"
        assert host.token(BG[view]) == OWN_DARK
        assert host.style("body", "color") == OWN_DARK_TEXT

        # Back to the host's own palette.
        assert _choose_theme(host, view, "default") == "default"
        assert host.token(BG[view]) == HOST_DARK


@real_browser
@pytest.mark.parametrize("view", VIEWS)
def test_a_chosen_theme_survives_a_theme_change_under_it(tmp_path: Path, use_browser, view) -> None:
    """The reader's choice is theirs: a host that changes its own theme does not undo it."""
    with mounted(served(view), tmp_path, theme="dark") as host:
        assert _choose_theme(host, view, "dark") == "dark"
        host.context(theme="light", styles={"variables": LIGHT})
        host.settle(0.2)
        assert host.token(BG[view]) == OWN_DARK
        assert host.style("body", "color") == OWN_DARK_TEXT
        assert _chosen_theme(host, view) == "dark"


@real_browser
@pytest.mark.parametrize("view", VIEWS)
def test_a_variable_that_could_end_the_declaration_is_refused(tmp_path: Path, use_browser, view) -> None:
    """A host value goes into a CSS declaration, so one that could close it is dropped —
    and a legitimate color-mix() expression is not."""
    mix = "color-mix(in srgb, #0d1117 100%, transparent)"
    variables = dict(DARK)
    variables["--color-text-primary"] = "red;}body{display:none"
    variables["--color-background-primary"] = mix
    with mounted(served(view), tmp_path, theme="dark", variables=variables) as host:
        assert host.style("body", "display") == "block"
        assert host.style("body", "color") == OWN_DARK_TEXT  # the refused one falls back
        # A browser serialises a mixed colour in its own notation, so the expectation is
        # what this browser makes of the same expression.
        resolved = host.eval(
            "(function(){var d=document.createElement('div');"
            f"d.style.background={_js(mix)};document.body.appendChild(d);"
            "var c=getComputedStyle(d).backgroundColor;d.remove();return c;})()")
        assert host.token(BG[view]) == resolved


@real_browser
@pytest.mark.parametrize("view", VIEWS)
def test_a_view_paints_the_hosts_own_ground(tmp_path: Path, use_browser, view) -> None:
    """The view covers whatever the host puts behind the frame with the host's primary
    background, so it sits on the same ground as the conversation instead of on the card a
    host may draw the frame as."""
    with mounted(served(view), tmp_path, theme="dark") as host:
        assert host.style("body", "backgroundColor") == HOST_DARK
        # Read off the screen: the colour the host page is painted behind the frame does not
        # reach the reader, the host's own primary background does.
        pixel, _ = host.surface_pixel()
        assert pixel != (1, 2, 3)
        assert pixel == tuple(int(DARK["--color-background-primary"].lstrip("#")[i:i + 2], 16)
                              for i in (0, 2, 4))
        # Text comes from the palette too, so it is legible on that ground.
        assert host.style("body", "color") == f"rgb({_rgb(DARK['--color-text-primary'])})"


@real_browser
@pytest.mark.parametrize("view", VIEWS)
def test_a_host_with_no_palette_shows_its_own_page_through(tmp_path: Path, use_browser, view) -> None:
    """A host that sends no background (Kiro CLI) gets no ground from the view: the colour
    the host page is painted behind the frame is what the reader sees around the content,
    so there is no seam between a view's ground and the page's."""
    with mounted(served(view), tmp_path, theme="dark", variables={}) as host:
        assert host.style("body", "backgroundColor") == "rgba(0, 0, 0, 0)"
        pixel, _ = host.surface_pixel()
        assert pixel == (1, 2, 3)


@real_browser
@pytest.mark.parametrize("view", VIEWS)
def test_a_chosen_theme_paints_its_own_ground(tmp_path: Path, use_browser, view) -> None:
    """The host page does not follow a theme the reader chose inside the view, so the view
    paints its own --bg then, on a host with a palette and on one without."""
    for variables in (None, {}):
        with mounted(served(view), tmp_path, theme="dark", variables=variables) as host:
            assert _choose_theme(host, view, "light") == "light"
            assert host.style("body", "backgroundColor") == OWN_LIGHT
            pixel, _ = host.surface_pixel()
            assert pixel == _screen(host, OWN_LIGHT), (variables, pixel)
            # Back to the host's: its ground again, or none.
            assert _choose_theme(host, view, "default") == "default"
            pixel, _ = host.surface_pixel()
            expected = (1, 2, 3) if variables == {} else _screen(host, HOST_DARK)
            assert pixel == expected, (variables, pixel)


@real_browser
@pytest.mark.parametrize("view", VIEWS)
def test_a_view_takes_the_hosts_fonts_radii_and_border_width(tmp_path: Path, use_browser, view) -> None:
    """These arrive independently of the colours, and Kiro Crew sends only some of them, so
    each is read with the value the view drew before as its fallback."""
    surface = view == apps.DECK_VIEWER
    variables = dict(DARK)
    variables["--font-sans"] = "Courier New"
    variables["--font-mono"] = "Courier New"
    variables["--border-width-regular"] = "3px"
    # The radii are a scale a host sends step by step. A gallery button is the sm step
    # (base.css). The surface reads the lg step as its --radius (host-theme.css) and draws a
    # chrome button at radius-md, 2 px less (theme-names.css).
    variables["--border-radius-lg" if surface else "--border-radius-sm"] = "15px"
    # The border width is read where each view draws a border. A button has none — it takes
    # a background on hover instead — so it is read from the settings panel in both views.
    bordered = dom.CHROME["settings-panel"] if surface else "#settings-panel"
    button = dom.CHROME["settings"] if surface else "button"
    with mounted(served(view), tmp_path, theme="dark", variables=variables) as host:
        assert host.style("body", "fontFamily") == '"Courier New"'
        radius = host.style(button, "borderRadius")
        assert radius == ("13px" if surface else "15px"), radius
        if surface:
            dom.open_settings(host)
        assert host.style(bordered, "borderTopWidth") == "3px"

    with mounted(served(view), tmp_path, theme="dark") as host:
        assert "system-ui" in host.style("body", "fontFamily")
        assert host.style(button, "borderRadius") == ("8px" if surface else "5px")
        if surface:
            dom.open_settings(host)
        assert host.style(bordered, "borderTopWidth") == "1px"


@real_browser
@pytest.mark.parametrize("view", VIEWS)
def test_a_view_keeps_the_hosts_chrome_clear(tmp_path: Path, use_browser, view) -> None:
    """A host that reserves edges for its own chrome sends safe-area insets."""
    padded = PADDED[view]
    with mounted(served(view), tmp_path, theme="dark") as host:
        assert host.style(padded, "paddingTop") == "12px"
        host.context(safeAreaInsets={"top": 40, "right": 8, "bottom": 0, "left": 8})
        assert host.wait(f'window.viewStyle({_js(padded)},"paddingTop") === "52px"'), host.style(padded, "paddingTop")
        assert host.style(padded, "paddingLeft") == "20px"
        assert host.style(padded, "paddingBottom") == "12px"
        # Refused values leave the padding alone.
        host.context(safeAreaInsets={"top": "40px", "left": -5})
        assert host.wait(f'window.viewStyle({_js(padded)},"paddingTop") === "12px"'), host.style(padded, "paddingTop")


@real_browser
def test_the_slide_stage_is_outlined_only_when_it_has_no_slide(tmp_path: Path, use_browser) -> None:
    """A slide fills the stage, and an outline around it is a frame the deck did not ask for.
    With no slide the stage's fill is the host's secondary surface, which a host that draws
    the frame as a card paints the card with, so then it needs an edge of its own."""
    slugs = ["cover", "points"]
    before, _ = _payloads(SIXTEEN_NINE_BOX, slugs, made=[], declare_size=True)
    after, previews = _payloads(SIXTEEN_NINE_BOX, slugs, declare_size=True)
    with mounted(served(apps.DECK_VIEWER), tmp_path, theme="dark", answers=_answers(before, {})) as host:
        host.set_width(770)
        host.tool_result({"structuredContent": {"deck_id": before["deck_id"], "tab": "slides"}})
        # No slide is built yet, so the stage says so.
        assert host.wait(f"window.viewCount({_js(dom.STAGE)}) === 1"), host.log()
        assert dom.shows(host, dom.words("deckSurface.slides.notBuilt"), dom.STAGE)
        assert host.style(dom.STAGE, "borderTopWidth") == "1px"
        # What the view draws once the slide is made.
        host.answers(_answers(after, previews))
        assert host.wait(f"window.viewCount({_js(dom.DRAWN)}) > 0", 20), "the slide that was made is not drawn"
        assert host.wait(f'window.viewStyle({_js(dom.STAGE)},"borderTopWidth") === "0px"'), \
            host.style(dom.STAGE, "borderTopWidth")


@real_browser
@pytest.mark.parametrize(("ratio", "portrait"), [("16/9", False), ("4/3", False), ("1080/1920", True)])
def test_the_slide_box_takes_the_decks_own_shape(tmp_path: Path, use_browser, ratio, portrait) -> None:
    """A deck is not always 16:9. The stage's shape comes from the deck's slide size. In an
    inline view the stage's width decides: as wide as the panel, at most 1280 px, and as tall
    as the deck's shape makes it (design §6.8, ``content``), so a portrait deck is taller than
    it is wide rather than being stretched to a 16:9 box."""
    shape = [int(part) for part in ratio.split("/")]
    view, previews = _payloads(f"0 0 {shape[0] * 20} {shape[1] * 20}", ["cover"])
    with mounted(served(apps.DECK_VIEWER), tmp_path, theme="dark", answers=_answers(view, previews)) as host:
        host.set_width(770)
        dom.started(host, view["deck_id"])
        host.settle(0.2)
        box = json.loads(host.eval(
            '(function(){var d=document.getElementById("frame").contentDocument;'
            f"var s=d.querySelector({_js(dom.STAGE)}),r=s.getBoundingClientRect(),b=s.parentElement.getBoundingClientRect();"
            "return JSON.stringify([Math.round(r.width),Math.round(r.height),Math.round(b.width),Math.round(b.height)]);})()"))
        width, height, room_width, room_height = box
        assert width > 0 and height > 0, box
        assert abs(width / height - shape[0] / shape[1]) < 0.02, box
        # As wide as the box the stage is laid out in (at most 1280 px), whatever its shape.
        assert width <= room_width + 1 and height <= room_height + 1, box
        assert abs(width - min(room_width, 1280)) <= 1, box
        assert portrait is (height > width), box


def _js(value: str) -> str:
    return json.dumps(value)


def _screen(host, colour: str) -> tuple[int, int, int]:
    """The sRGB pixel this browser draws ``colour`` as, read back off a canvas."""
    return tuple(json.loads(host.eval(
        "(function(){var c=document.createElement('canvas');c.width=c.height=1;"
        "var x=c.getContext('2d');"
        f"x.fillStyle={_js(colour)};x.fillRect(0,0,1,1);"
        "return JSON.stringify(Array.from(x.getImageData(0,0,1,1).data).slice(0,3));})()")))


def _rgb(hex_colour: str) -> str:
    value = hex_colour.lstrip("#")
    return ", ".join(str(int(value[i:i + 2], 16)) for i in (0, 2, 4))
