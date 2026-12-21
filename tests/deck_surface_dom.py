# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""The selectors a test may read in the served deck viewer: the DOM contract of design §10.3."""

from __future__ import annotations

import json
from functools import cache
from pathlib import Path

ROOT = '[data-surface="root"]'
TAB = '[data-surface="tab"]'
PANEL = '[data-surface="panel"]'
STAGE = '[data-surface="stage"]'
THUMB = '[data-surface="thumb"]'
TRAY = '[data-surface="tray"]'
CARD = '[data-surface="card"]'
FRAME = '[data-surface="frame"]'
NOTICE = '[data-surface="notice"]'
OUTLINE_ROW = '[data-surface="outline-row"]'
OUTLINE_DETAIL = '[data-surface="outline-detail"]'
DOC = '[data-surface="doc"]'
#: What stands where the panels go while the deck is on its way or could not be had
#: (``ReadState.tsx``: ``role="status"`` loading, ``role="alert"`` failed).
READ_STATE = '[data-surface="read-state"]'
#: The outline check's result, its value ``ok`` / ``warning`` / ``error`` (``CheckFindings.tsx``).
CHECK = "[data-surface-check]"
#: The check's list of findings, open when asked (``CheckFindings.tsx``).
CHECK_LIST = "[data-surface-check-list]"
#: The chip on an outline row the check names, its value the level (``OutlineRow.tsx``).
CHECK_MARK = "[data-surface-check-mark]"
#: The findings for one slide in its outline detail (``OutlineDetail.tsx``).
CHECK_DETAIL = "[data-surface-check-detail]"
#: ``ViewChrome``'s controls by name.
CHROME = {
    name: f'[data-chrome="{name}"]'
    for name in ("reload", "settings", "fold", "fullscreen", "settings-panel", "lang", "theme", "status")
}
#: The slide drawn on the stage (``Stage.tsx``: ``role="img"`` named by the slide).
DRAWN = f"{STAGE} [role=img]"
#: A slide on its way (``Stage.tsx``: ``role="status"`` with the loading word).
BUSY = f"{STAGE} [role=status]"
#: A comment's frame on the slide (``ReviewSlideLayer.tsx``: ``role="button"`` named by the comment).
MARK = f"{STAGE} [role=button]"
#: The comment tool on the Slides tab (``ReviewToolButton.tsx``: the button there with ``aria-pressed``).
COMMENT_TOOL = f'{PANEL}[data-tab="slides"] button[aria-pressed]'
#: The field a comment is written in, in its card.
CARD_FIELD = f"{CARD} textarea"

_MESSAGES = Path(__file__).resolve().parents[1] / "web-ui" / "messages"
#: Elements of a role without the attribute, by their tag (the roles these tests look for).
_IMPLICIT = {
    "button": "button",
    "heading": "h1,h2,h3,h4,h5,h6",
    "link": "a[href]",
    "textbox": 'textarea,input:not([type]),input[type="text"],input[type="search"]',
}


def root_in(state: str) -> str:
    """The surface's root once its ``data-state`` is ``state`` (empty, loading, failed, ready)."""
    return f'{ROOT}[data-state="{state}"]'


def tab(name: str) -> str:
    return f'{TAB}[data-tab="{name}"]'


def panel(name: str) -> str:
    return f'{PANEL}[data-tab="{name}"]'


def thumb(slug: str) -> str:
    return f'{THUMB}[data-slide="{slug}"]'


def outline_row(slug: str) -> str:
    return f'{OUTLINE_ROW}[data-slug="{slug}"]'


def block_frame(name: str) -> str:
    return f'{FRAME}[data-name="{name}"]'


# --- readings of the contract (design §10.3): roles, names, data-surface-*, data-chrome ----------


def _js(value) -> str:
    return json.dumps(value)


def _named(name: str, role: str, within: str = "") -> str:
    """A JS expression: the elements of ``role`` in the view (or inside the first element
    ``within`` names) whose ``aria-label`` or trimmed text is ``name``."""
    selector = f"[role={role}]" + (f",{_IMPLICIT[role]}" if role in _IMPLICIT else "")
    scope = "document.getElementById('frame').contentDocument"
    if within:
        scope = f"({scope}.querySelector({_js(within)}) || document.createElement('div'))"
    return (
        "Array.prototype.filter.call("
        f"{scope}.querySelectorAll({_js(selector)}),"
        f"function (n) {{ return n.getAttribute('aria-label') === {_js(name)}"
        f" || n.textContent.trim() === {_js(name)}; }})"
    )


@cache
def _messages(locale: str) -> dict:
    return json.loads((_MESSAGES / f"{locale}.json").read_text(encoding="utf-8"))


def words(key: str, locale: str = "en") -> str:
    """The Web UI's words for ``key`` (``"deckSurface.slides.keysInBlock"``) in ``locale``, as
    written in web-ui/messages: an ICU string is returned with its placeholders."""
    value = _messages(locale)
    for part in key.split("."):
        value = value[part]
    assert isinstance(value, str), f"{key} is not one message"
    return value


def state(host) -> str | None:
    """The surface's ``data-state``: empty, loading, failed or ready."""
    return host.attr(ROOT, "data-state")


def stage_slug(host) -> str | None:
    """The slug of the slide on the stage: the thumbnail marked ``aria-current``."""
    return host.attr(f'{THUMB}[aria-current="true"]', "data-slide")


def started(host, deck_id: str, tab: str = "slides") -> None:
    """Hand the view its deck the way a host does, opened on ``tab``, and wait until the surface
    is ready (and, on Slides, a slide is drawn)."""
    host.tool_result({"structuredContent": {"deck_id": deck_id, "tab": tab}})
    assert host.wait(f"window.viewCount({_js(root_in('ready'))}) > 0"), f"the surface is {state(host)}: {host.log()}"
    if tab == "slides":
        assert host.wait(f"window.viewCount({_js(DRAWN)}) > 0"), f"no slide was drawn: {host.log()}"


_CURRENT = json.dumps(f'{THUMB}[aria-current="true"]')


def go(host, slug: str, slugs: list[str]) -> None:
    """Step to ``slug`` of a deck of ``slugs`` with the view's own keys, and wait until it is the
    slide on the stage."""
    for _ in range(len(slugs)):
        at = stage_slug(host)
        if at == slug:
            break
        host.press("ArrowRight" if slugs.index(slug) > slugs.index(at) else "ArrowLeft")
        host.wait(f"window.viewAttr({_CURRENT}, 'data-slide') !== {_js(at)}", 2)
    assert stage_slug(host) == slug, host.log()


def press_tab(host, name: str) -> None:
    """Press the tab ``name`` (``brief``, ``artDirection``, ``outline``, ``slides``) and wait until
    it is the selected one."""
    assert host.click(tab(name)), f"no tab {name}"
    assert host.wait(f"window.viewAttr({_js(tab(name))}, 'aria-selected') === 'true'"), f"{name} was not selected"


def header_box(host) -> tuple[float, float, float, float] | None:
    """``(left, top, right, bottom)`` of the header: the nearest element holding both the first
    tab and the full-screen control."""
    out = host.eval(
        "(function () {"
        " var doc = document.getElementById('frame').contentDocument;"
        f" var a = doc.querySelector({_js(TAB)}), b = doc.querySelector({_js(CHROME['fullscreen'])});"
        " if (!a || !b) return null;"
        " var n = a; while (n && !n.contains(b)) n = n.parentElement;"
        " if (!n) return null;"
        " var r = n.getBoundingClientRect();"
        " return JSON.stringify([r.left, r.top, r.right, r.bottom]); })()")
    return tuple(json.loads(out)) if out else None


def named_count(host, name: str, role: str = "button", within: str = "") -> int:
    """How many elements of ``role`` the view (or the element ``within``) names ``name``."""
    return host.eval(f"{_named(name, role, within)}.length")


def click_named(host, name: str, role: str = "button", within: str = "") -> bool:
    """Click the first element of ``role`` named ``name`` (inside ``within``, when given);
    ``False`` when there is none."""
    return host.eval(
        f"(function () {{ var n = {_named(name, role, within)}[0]; if (!n) return false;"
        f" window.hostLog.push('click ' + {_js(name)}); n.click(); return true; }})()")


def named_attr(host, name: str, attribute: str, role: str = "button", within: str = "") -> str | None:
    """An attribute of the first element of ``role`` named ``name`` (inside ``within``, when
    given); ``None`` when there is no such element or it has no such attribute."""
    return host.eval(
        f"(function () {{ var n = {_named(name, role, within)}[0];"
        f" return n ? n.getAttribute({_js(attribute)}) : null; }})()")


def _drawn(selector: str) -> str:
    """A JS expression: the first element ``selector`` names that is drawn (not inside
    ``display: none``), else the first one, else null. The outline draws a slide's detail in two
    places and shows one of them for the width."""
    return (
        "(function () { var all = document.getElementById('frame').contentDocument"
        f".querySelectorAll({_js(selector)});"
        " return Array.prototype.find.call(all, function (e) { return e.getClientRects().length > 0; })"
        " || all[0] || null; })()")


def drawn_count(host, selector: str) -> int:
    """How many of the elements ``selector`` names are drawn."""
    return host.eval(
        "Array.prototype.filter.call(document.getElementById('frame').contentDocument"
        f".querySelectorAll({_js(selector)}), function (e) {{ return e.getClientRects().length > 0; }}).length")


def value(host, selector: str) -> str | None:
    """The ``value`` of the field ``selector`` names that is drawn."""
    return host.eval(f"(function () {{ var n = {_drawn(selector)}; return n ? String(n.value) : null; }})()")


def type_into(host, selector: str, value: str) -> str | None:
    """Type ``value`` into a field the surface draws with React (the drawn one where
    ``selector`` names more): the element prototype's own ``value`` setter, then ``input``
    (``Host.type`` sets ``.value``, which React does not hear)."""
    return host.eval(
        "(function () {"
        f" var n = {_drawn(selector)};"
        " if (!n) return null;"
        " var proto = Object.getPrototypeOf(n);"
        " Object.getOwnPropertyDescriptor(proto, 'value').set.call(n, " + _js(value) + ");"
        " n.dispatchEvent(new Event('input', { bubbles: true }));"
        " return String(n.value); })()")


def choose(host, name: str, value: str) -> str | None:
    """Choose ``value`` in the settings' ``name`` control (``lang``, ``theme``) the way a reader
    does: open the settings, choose, close them again. Returns what the control holds."""
    open_settings(host)
    chosen = host.choose(CHROME[name], value)
    assert host.click(CHROME["settings"]), "no settings button"
    return chosen


def chosen(host, name: str) -> str | None:
    """What the settings' ``name`` control (``lang``, ``theme``) holds, read with them open."""
    open_settings(host)
    value = host.value(CHROME[name])
    assert host.click(CHROME["settings"]), "no settings button"
    return value


def open_settings(host) -> None:
    """Open the settings panel, unless it is open."""
    if host.count(CHROME["settings-panel"]) == 0:
        assert host.click(CHROME["settings"]), "no settings button"
    assert host.wait(f"window.viewCount({_js(CHROME['settings-panel'])}) === 1"), "the settings did not open"


def shows(host, text: str, selector: str = ROOT) -> bool:
    """Whether the words ``text`` are drawn inside ``selector`` (its rendered text, so what a
    hidden panel holds does not count)."""
    return host.eval(
        f"(function () {{ var n = document.getElementById('frame').contentDocument.querySelector({_js(selector)});"
        f" return !!n && n.innerText.indexOf({_js(text)}) >= 0; }})()")


def _centre_of(selector: str) -> str:
    """A JS expression: the element under the middle of ``selector``, or null."""
    return (
        "(function () { var d = document.getElementById('frame').contentDocument;"
        f" var n = d.querySelector({_js(selector)}); if (!n) return null;"
        " var r = n.getBoundingClientRect();"
        " return d.elementFromPoint((r.left + r.right) / 2, (r.top + r.bottom) / 2); })()")


def on_top(host, selector: str) -> bool:
    """Whether what the pointer reaches at the middle of ``selector`` is that element (or
    inside it): nothing is drawn over it there."""
    return host.eval(
        f"(function () {{ var n = document.getElementById('frame').contentDocument.querySelector({_js(selector)});"
        f" var hit = {_centre_of(selector)}; return !!n && !!hit && n.contains(hit); }})()")


def cursor_over(host, selector: str) -> str | None:
    """The pointer's shape over the middle of ``selector``."""
    return host.eval(
        f"(function () {{ var hit = {_centre_of(selector)};"
        " return hit ? getComputedStyle(hit).cursor : null; })()")

