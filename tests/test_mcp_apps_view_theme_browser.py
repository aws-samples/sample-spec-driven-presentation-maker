# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""The views' palette, in a real browser: the host's, the OS's, or the reader's choice.

Run by the browser job (``SDPM_TEST_BROWSER=1``); the colours are read off the rendered
document, so a fallback that never applies cannot pass.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from mcp_app_host import DARK, LIGHT, mounted

from sdpm.engine.html.browser import find_browser
from sdpm.tools import apps

real_browser = pytest.mark.skipif(
    os.environ.get("SDPM_TEST_BROWSER") != "1",
    reason="real-browser check: set SDPM_TEST_BROWSER=1 with Chrome or Edge installed")

_ENV_BROWSER = os.environ.get("SDPM_BROWSER")

# rgb() of the two hosts' background, and of each view's own dark and light fallback.
HOST_DARK = "rgb(13, 17, 23)"
HOST_LIGHT = "rgb(255, 255, 255)"
OWN_DARK = "rgb(22, 27, 34)"
OWN_LIGHT = "rgb(255, 255, 255)"
OWN_DARK_TEXT = "rgb(230, 237, 243)"
OWN_LIGHT_TEXT = "rgb(29, 29, 31)"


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


VIEWS = [apps.DECK_VIEWER, apps.GALLERY]


@real_browser
@pytest.mark.parametrize("view", VIEWS)
def test_a_view_paints_in_the_hosts_palette(tmp_path: Path, use_browser, view) -> None:
    with mounted(apps.view_html(view), tmp_path, theme="dark") as host:
        # --bg is the surface the view paints its own panels and fields with.
        assert host.token("--bg") == HOST_DARK
        assert host.style("body", "color") == f"rgb({_rgb(DARK['--color-text-primary'])})"
        # The frame's own scheme follows the host, so native controls match the surface.
        assert host.style(":root", "colorScheme") == "dark"


@real_browser
@pytest.mark.parametrize("view", VIEWS)
def test_a_view_follows_a_theme_change_under_it(tmp_path: Path, use_browser, view) -> None:
    with mounted(apps.view_html(view), tmp_path, theme="dark") as host:
        assert host.token("--bg") == HOST_DARK
        host.context(theme="light", styles={"variables": LIGHT})
        assert host.wait('window.viewStyle(":root","colorScheme") === "light"'), \
            host.style(":root", "colorScheme")
        assert host.token("--bg") == HOST_LIGHT
        assert host.style("body", "color") == f"rgb({_rgb(LIGHT['--color-text-primary'])})"


@real_browser
@pytest.mark.parametrize("view", VIEWS)
def test_a_host_with_no_palette_leaves_the_scheme_to_its_theme(tmp_path: Path, use_browser, view) -> None:
    """Colours arrive all or nothing. With none, the view's own pair resolves against the
    theme the host still sent — not the light fallback."""
    with mounted(apps.view_html(view), tmp_path, theme="dark", variables={}) as host:
        assert host.token("--bg") == OWN_DARK
        assert host.style("body", "color") == OWN_DARK_TEXT


@real_browser
@pytest.mark.parametrize("view", VIEWS)
def test_a_host_that_says_nothing_leaves_the_scheme_to_the_os(tmp_path: Path, use_browser, view) -> None:
    """No theme and no palette: the document keeps ``light dark``, so the OS decides. The
    test browser reports no dark preference, so the light half is what renders."""
    with mounted(apps.view_html(view), tmp_path, theme="", variables={}) as host:
        assert host.style(":root", "colorScheme") == "light dark"
        assert host.token("--bg") == OWN_LIGHT
        assert host.style("body", "color") == OWN_LIGHT_TEXT


@real_browser
@pytest.mark.parametrize("view", VIEWS)
def test_the_reader_chooses_dark_or_light_over_the_host(tmp_path: Path, use_browser, view) -> None:
    with mounted(apps.view_html(view), tmp_path, theme="dark") as host:
        assert host.value("#theme") == "default"
        assert host.token("--bg") == HOST_DARK

        # Light inside a dark host: the host's dark colours must stop applying, or the
        # chosen scheme would paint light text on them.
        assert host.choose("#theme", "light") == "light"
        assert host.token("--bg") == OWN_LIGHT
        assert host.style("body", "color") == OWN_LIGHT_TEXT
        assert host.style(":root", "colorScheme") == "light"

        assert host.choose("#theme", "dark") == "dark"
        assert host.token("--bg") == OWN_DARK
        assert host.style("body", "color") == OWN_DARK_TEXT

        # Back to the host's own palette.
        assert host.choose("#theme", "default") == "default"
        assert host.token("--bg") == HOST_DARK


@real_browser
@pytest.mark.parametrize("view", VIEWS)
def test_a_chosen_theme_survives_a_theme_change_under_it(tmp_path: Path, use_browser, view) -> None:
    """The reader's choice is theirs: a host that changes its own theme does not undo it."""
    with mounted(apps.view_html(view), tmp_path, theme="dark") as host:
        assert host.choose("#theme", "dark") == "dark"
        host.context(theme="light", styles={"variables": LIGHT})
        host.settle(0.2)
        assert host.token("--bg") == OWN_DARK
        assert host.style("body", "color") == OWN_DARK_TEXT
        assert host.value("#theme") == "dark"


@real_browser
@pytest.mark.parametrize("view", VIEWS)
def test_a_variable_that_could_end_the_declaration_is_refused(tmp_path: Path, use_browser, view) -> None:
    """A host value goes into a CSS declaration, so one that could close it is dropped —
    and a legitimate color-mix() expression is not."""
    mix = "color-mix(in srgb, #0d1117 100%, transparent)"
    variables = dict(DARK)
    variables["--color-text-primary"] = "red;}body{display:none"
    variables["--color-background-primary"] = mix
    with mounted(apps.view_html(view), tmp_path, theme="dark", variables=variables) as host:
        assert host.style("body", "display") == "block"
        assert host.style("body", "color") == OWN_DARK_TEXT  # the refused one falls back
        # A browser serialises a mixed colour in its own notation, so the expectation is
        # what this browser makes of the same expression.
        resolved = host.eval(
            "(function(){var d=document.createElement('div');"
            f"d.style.background={_js(mix)};document.body.appendChild(d);"
            "var c=getComputedStyle(d).backgroundColor;d.remove();return c;})()")
        assert host.token("--bg") == resolved


@real_browser
@pytest.mark.parametrize("view", VIEWS)
def test_a_view_paints_the_hosts_own_ground(tmp_path: Path, use_browser, view) -> None:
    """The view covers whatever the host puts behind the frame with the host's primary
    background, so it sits on the same ground as the conversation instead of on the card a
    host may draw the frame as."""
    with mounted(apps.view_html(view), tmp_path, theme="dark") as host:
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
def test_a_view_takes_the_hosts_fonts_radii_and_border_width(tmp_path: Path, use_browser, view) -> None:
    """These arrive independently of the colours, and Kiro Crew sends only some of them, so
    each is read with the value the view drew before as its fallback."""
    variables = dict(DARK)
    variables["--font-sans"] = "Courier New"
    variables["--font-mono"] = "Courier New"
    variables["--border-radius-md"] = "15px"
    variables["--border-width-regular"] = "3px"
    with mounted(apps.view_html(view), tmp_path, theme="dark", variables=variables) as host:
        assert host.style("body", "fontFamily") == '"Courier New"'
        button = host.style("button", "borderRadius")
        assert button == "15px", button
        assert host.style("button", "borderTopWidth") == "3px"

    with mounted(apps.view_html(view), tmp_path, theme="dark") as host:
        assert "system-ui" in host.style("body", "fontFamily")
        assert host.style("button", "borderRadius") == "6px"
        assert host.style("button", "borderTopWidth") == "1px"


@real_browser
@pytest.mark.parametrize("view", VIEWS)
def test_a_view_keeps_the_hosts_chrome_clear(tmp_path: Path, use_browser, view) -> None:
    """A host that reserves edges for its own chrome sends safe-area insets."""
    with mounted(apps.view_html(view), tmp_path, theme="dark") as host:
        assert host.style("#app", "paddingTop") == "12px"
        host.context(safeAreaInsets={"top": 40, "right": 8, "bottom": 0, "left": 8})
        assert host.wait('window.viewStyle("#app","paddingTop") === "52px"'), host.style("#app", "paddingTop")
        assert host.style("#app", "paddingLeft") == "20px"
        assert host.style("#app", "paddingBottom") == "12px"
        # Refused values leave the padding alone.
        host.context(safeAreaInsets={"top": "40px", "left": -5})
        assert host.wait('window.viewStyle("#app","paddingTop") === "12px"'), host.style("#app", "paddingTop")


@real_browser
def test_the_slide_stage_is_outlined_only_when_it_has_no_slide(tmp_path: Path, use_browser) -> None:
    """A slide fills the stage, and an outline around it is a frame the deck did not ask for.
    With no slide the stage's fill is the host's secondary surface, which a host that draws
    the frame as a card paints the card with, so then it needs an edge of its own."""
    with mounted(apps.view_html(apps.DECK_VIEWER), tmp_path, theme="dark") as host:
        # This host passes no deck, so the stage starts on its "Select a slide" message.
        assert host.eval('!!document.getElementById("frame").contentDocument'
                         '.querySelector("#stage .none")')
        assert host.style("#stage", "borderTopWidth") == "1px"
        # What the view puts there once a preview arrives.
        host.eval('(function(){var d=document.getElementById("frame").contentDocument;'
                  'var s=d.getElementById("stage");s.textContent="";'
                  's.appendChild(d.createElement("img"));})();0')
        assert host.wait('window.viewStyle("#stage","borderTopWidth") === "0px"'), \
            host.style("#stage", "borderTopWidth")


def _js(value: str) -> str:
    return json.dumps(value)


def _rgb(hex_colour: str) -> str:
    value = hex_colour.lstrip("#")
    return ", ".join(str(int(value[i:i + 2], 16)) for i in (0, 2, 4))
