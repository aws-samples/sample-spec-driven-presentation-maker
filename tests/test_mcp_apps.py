# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""MCP Apps rules in ``sdpm.tools.apps`` (no server): declarations, visibility, views, previews.

``ui_capable`` is the one check for "the client declared MCP Apps" in initialize; ``declared``
adds the per-request form.
"""

from __future__ import annotations

import fnmatch
import json
import re
import tomllib
from pathlib import Path
from types import SimpleNamespace

import pytest
from mcp import types

from sdpm.tools import apps
from sdpm.tools.apps import gallery

_UI = {apps.UI_EXTENSION: {"mimeTypes": [apps.APP_MIME]}}
ICON = b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><path d="M0 0h24"/></svg>'


def _params(extensions=None) -> types.InitializeRequestParams:
    extra = {"extensions": extensions} if extensions is not None else {}
    try:
        capabilities = types.ClientCapabilities(**extra)
    except ValueError:  # mcp 2.x types refuse an odd shape; the rule must still say no
        return SimpleNamespace(capabilities=SimpleNamespace(extensions=extensions))
    return types.InitializeRequestParams(
        protocolVersion=types.LATEST_PROTOCOL_VERSION,
        capabilities=capabilities,
        clientInfo=types.Implementation(name="t", version="1"),
    )


def _meta(extensions) -> dict:
    return {apps.CLIENT_CAPABILITIES_META: {"extensions": extensions}}


@pytest.mark.parametrize(("extensions", "expected"), [
    ({apps.UI_EXTENSION: {"mimeTypes": [apps.APP_MIME]}}, True),
    ({apps.UI_EXTENSION: {}}, True),
    (None, False),
    ({"io.example/other": {}}, False),
    ({apps.UI_EXTENSION: True}, False),
    ({apps.UI_EXTENSION: None}, False),
    ([apps.UI_EXTENSION], False),
])
def test_ui_capable_reads_the_initialize_extensions(extensions, expected) -> None:
    assert apps.ui_capable(_params(extensions)) is expected


def test_ui_capable_without_params_or_with_a_native_field() -> None:
    assert apps.ui_capable(None) is False
    assert apps.ui_capable(SimpleNamespace(capabilities=None)) is False
    native = SimpleNamespace(capabilities=SimpleNamespace(extensions={apps.UI_EXTENSION: {}}))
    assert apps.ui_capable(native) is True
    assert apps.ui_capable(object()) is False


def test_declared_in_initialize_or_per_request() -> None:
    assert apps.declared(_params(_UI), None)
    assert apps.declared(_params({apps.UI_EXTENSION: {}}), None)
    assert apps.declared(None, _meta(_UI))
    assert apps.declared(_params(), {apps.CLIENT_CAPABILITIES_META: {"extensions": _UI}})
    assert not apps.declared(None, None)
    assert not apps.declared(_params(), None)
    assert not apps.declared(_params({"io.example/other": {}}), _meta({"io.example/other": {}}))
    assert not apps.declared(_params(), {})
    for odd in (object(), "x", 3, SimpleNamespace(model_extra="x"), {apps.CLIENT_CAPABILITIES_META: "x"},
                {apps.CLIENT_CAPABILITIES_META: {"extensions": {apps.UI_EXTENSION: True}}}):
        assert not apps.declared(odd, odd)


def test_model_listed() -> None:
    assert apps.model_listed(None)
    assert apps.model_listed({})
    assert apps.model_listed({"ui": {"resourceUri": "ui://x"}})
    assert apps.model_listed({"ui": {"visibility": ["model", "app"]}})
    assert not apps.model_listed({"ui": {"visibility": ["app"]}})
    assert not apps.model_listed({"ui": {"visibility": []}})
    assert apps.model_listed({"ui": "x"})


def test_listed() -> None:
    app_only = {"ui": {"visibility": ["app"]}}
    assert apps.UI_ONLY_TOOLS == {apps.APP_TOOL, apps.DECK_TOOL}
    for name, meta in ((apps.APP_TOOL, app_only), (apps.DECK_TOOL, {"ui": {"resourceUri": "ui://x"}}),
                       ("check_specs", None), ("other", app_only)):
        assert apps.listed(name, meta, True)
    assert not apps.listed(apps.APP_TOOL, app_only, False)
    assert not apps.listed(apps.DECK_TOOL, {"ui": {"resourceUri": "ui://x"}}, False)
    assert not apps.listed("other", app_only, False)
    assert apps.listed("check_specs", {"ui": {"resourceUri": "ui://x"}}, False)
    assert apps.listed("check_specs", None, False)
    assert apps.listed(["unhashable"], None, False)


def test_view_uri_follows_the_document(monkeypatch: pytest.MonkeyPatch) -> None:
    uri = apps.view_uri(apps.GALLERY)
    assert re.fullmatch(r"ui://sdpm/style-gallery-[0-9a-f]{12}\.html", uri)
    assert apps.view_uri(apps.GALLERY) == uri
    monkeypatch.setattr(apps, "view_html", lambda name: "<html>changed</html>")
    assert apps.view_uri(apps.GALLERY) != uri


def test_the_gallery_view_carries_the_bridge_and_fetches_nothing() -> None:
    html = apps.view_html(apps.GALLERY)
    assert "/*__SDPM_BRIDGE__*/" not in html
    assert "window.sdpmBridge" in html and "ui/initialize" in html
    assert apps.APP_TOOL in html and '"style_previews"' in html
    assert not re.search(r"https?://", html)
    assert "<link" not in html and "@import" not in html
    assert not re.search(r"\ssrc\s*=", html)
    assert ".innerHTML" not in html
    for hook in ('data-action="use"', '"all"', 'id="back"', 'id="status"', 'id="count"', "dataset.style",
                 'id="theme"', 'value="default"', "bridge.setTheme", "light-dark(",
                 'id="settings"', 'id="fold"', 'id="fullscreen"', 'id="list-open"'):
        assert hook in html
    # Opening a style's slides does not change the host's layout: the full-screen control,
    # which is the bridge's, is the one place this view asks for a display mode.
    assert html.count("bridge.fullScreen(") == 1
    assert html.count("requestDisplayMode(") == 1


_VIEWS = Path(apps.__file__).resolve().parent / "views"


def test_the_gallery_draws_a_styles_slide_with_the_bridge() -> None:
    """The gallery's cards and "All slides" show a style's slide with one function and one box
    (``bridge.styleSlide``, ``.style-slide``). The deck viewer's Art direction tab draws it with
    the surface's ``ScaledFrame`` (web-ui/src/deck-surface/ui/ScaledFrame.test.tsx)."""
    bridge = (_VIEWS / "bridge.js").read_text(encoding="utf-8")
    assert bridge.count("bridge.styleSlide = function") == 1
    assert 'frame.setAttribute("sandbox", "")' in bridge.split("bridge.styleSlide = function")[1].split("};")[0]
    assert "\n.style-slide{" in (_VIEWS / "base.css").read_text(encoding="utf-8")
    own = (_VIEWS / f"{apps.GALLERY}.html").read_text(encoding="utf-8")
    assert "bridge.styleSlide(" in own, "the gallery draws a style's slide its own way"
    assert "data-preview-reset" not in own and "\n.style-slide{" not in own


@pytest.mark.parametrize("name", [apps.GALLERY, apps.DECK_VIEWER])
def test_a_view_carries_the_shared_policy_first(name: str) -> None:
    """The view's own policy is the ``mcp-view`` entry of engine/html/outer_page_csp.json, as a
    ``<meta>`` right after ``<meta charset>`` (a policy covers only what comes after it). That
    it holds in a browser is in test_mcp_apps_view_policy_browser.py (deck viewer) and
    test_mcp_apps_view_style_frame_browser.py (both views' style frames)."""
    source = Path(apps.__file__).resolve().parents[2] / "engine" / "html" / "outer_page_csp.json"
    directives = json.loads(source.read_text(encoding="utf-8"))["mcp-view"]
    policy = "; ".join(" ".join([name, *sources]) for name, sources in directives.items())
    assert apps.view_policy() == policy
    html = apps.view_html(name)
    head = html.split("<head>", 1)[1].lstrip()
    assert head.startswith(f'<meta charset="utf-8">\n<meta http-equiv="Content-Security-Policy" content="{policy}">\n')
    # The view's one <meta> policy; the others are the style frames', a string in bridge.js and,
    # in the deck viewer, the deck surface's copy (web-ui/src/deck-surface/ui/styleFrame.ts).
    assert html.count('<meta http-equiv="Content-Security-Policy"') == (3 if name == apps.DECK_VIEWER else 2)
    assert html.count("var STYLE_FRAME_META = '<meta http-equiv=\"Content-Security-Policy\"") == 1
    assert directives["default-src"] == ["'none'"]
    assert directives["frame-src"] == ["'none'"] and directives["connect-src"] == ["'none'"]
    assert "'unsafe-eval'" not in policy and '"' not in policy
    for sources in directives.values():
        assert not any(s == "*" or s.startswith(("http:", "https:")) for s in sources), sources


_BUILT = _VIEWS / "built"
_URLS = Path(__file__).resolve().parents[1] / "web-ui" / "scripts" / "view-url-allowlist.json"


def test_the_generated_deck_viewer_takes_what_every_view_shares() -> None:
    """``make views`` writes the deck viewer with a place for the bridge, the palette, the
    icons and the policy, once each, and none for base.css (the surface draws with Tailwind).
    Served, every place is filled and the document is the deck viewer, policy first."""
    written = (_BUILT / f"{apps.DECK_VIEWER}.html").read_text(encoding="utf-8")
    for mark in ("/*__SDPM_BRIDGE__*/", "/*__SDPM_TOKENS__*/", "<!--__SDPM_ICONS__-->", "<!--__SDPM_CSP__-->"):
        assert written.count(mark) == 1, f"the generated deck viewer asks for {mark} {written.count(mark)} times"
    assert "/*__SDPM_BASE_CSS__*/" not in written
    assert re.fullmatch(r"ui://sdpm/deck-viewer-[0-9a-f]{12}\.html", apps.view_uri(apps.DECK_VIEWER))
    served = apps.view_html(apps.DECK_VIEWER)
    assert "__SDPM_" not in served
    assert "window.sdpmBridge" in served and "ui/initialize" in served and "ui/notifications/tool-input" in served
    assert apps.APP_TOOL in served
    assert (_VIEWS / "icons.svg").read_text(encoding="utf-8") in served
    # bridge.js with the style frames' policy filled in.
    assert (_VIEWS / "bridge.js").read_text(encoding="utf-8").replace(
        apps._STYLE_FRAME_MARK, json.dumps(apps.style_frame_policy())) in served
    assert 'data-app="sdpm-deck-viewer"' in served
    head = served.split("<head>", 1)[1].lstrip()
    assert head.startswith(
        f'<meta charset="utf-8">\n<meta http-equiv="Content-Security-Policy" content="{apps.view_policy()}">\n')
    # One policy of the view's own; the other two name the style frames' policy (bridge.js and
    # the deck surface's copy, web-ui/src/deck-surface/ui/styleFrame.ts).
    assert served.count(f'content="{apps.view_policy()}"') == 1
    assert served.count("Content-Security-Policy") == 3
    assert served.count(apps.style_frame_policy()) == 2
    assert "<symbol" in served


def test_the_generated_deck_viewer_names_no_url_but_the_allowed_ones() -> None:
    """The build refuses a URL outside web-ui/scripts/view-url-allowlist.json; the served
    document (with the shared parts in) holds to the same list."""
    allowlist = json.loads(_URLS.read_text(encoding="utf-8"))
    allowed = {entry["text"] for entry in allowlist["allowed"]}
    found = re.findall(allowlist["pattern"], apps.view_html(apps.DECK_VIEWER))
    assert found
    assert set(found) <= allowed, sorted(set(found) - allowed)


def test_the_url_allowlist_names_only_what_the_generated_deck_viewer_holds() -> None:
    """Every entry is in the committed document (an ``optional`` one may be missing), and an
    entry with a ``count`` is there exactly that many times: the bare ``http://`` of marked's
    autolinks is once, so a second one built by concatenation fails."""
    allowlist = json.loads(_URLS.read_text(encoding="utf-8"))
    written = (_BUILT / f"{apps.DECK_VIEWER}.html").read_text(encoding="utf-8")
    found = re.findall(allowlist["pattern"], written)
    for entry in allowlist["allowed"]:
        times = found.count(entry["text"])
        if "count" in entry:
            assert times == entry["count"], (entry["text"], times)
        elif not entry.get("optional"):
            assert times > 0, f"{entry['text']} is not in the generated deck viewer: remove it from the list"


def test_a_view_is_its_own_document_or_else_the_generated_one(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> None:
    """The deck viewer is the document ``make views`` wrote; the gallery is its own."""
    assert apps._view_file(apps.DECK_VIEWER) == _BUILT / f"{apps.DECK_VIEWER}.html"
    assert apps._view_file(apps.GALLERY) == _VIEWS / f"{apps.GALLERY}.html"
    (tmp_path / "built").mkdir()
    (tmp_path / "built" / "x.html").write_text("<html>built</html>", encoding="utf-8")
    (tmp_path / "built" / "y.html").write_text("<html>built</html>", encoding="utf-8")
    (tmp_path / "y.html").write_text("<html>own</html>", encoding="utf-8")
    monkeypatch.setattr(apps, "_VIEWS", tmp_path)
    monkeypatch.setattr(apps, "_BUILT", tmp_path / "built")
    assert apps._view_file("x") == tmp_path / "built" / "x.html"
    assert apps._view_file("y") == tmp_path / "y.html"


def test_outer_page_policy_file_holds_the_view_and_web_ui_entries() -> None:
    """One file for every outer-page policy: the MCP Apps view (``mcp-view``) and the Web UI
    pages (``web-ui``, read by infra/lib/web-ui-stack.ts and web-ui/next.config.ts), and the
    policy of the frames that show a style (``style-frame``)."""
    source = Path(apps.__file__).resolve().parents[2] / "engine" / "html" / "outer_page_csp.json"
    data = json.loads(source.read_text(encoding="utf-8"))
    assert set(data) - {"$comment"} == {"mcp-view", "web-ui", "style-frame"}
    assert data["web-ui"] == {"frame-src": ["{decks}"]}
    assert not (Path(__file__).resolve().parents[1] / "shared" / "outer_page_csp.json").exists()


def test_the_style_frame_policy_allows_no_script_and_no_request() -> None:
    """``style-frame``: what a frame showing a style may load is inline styles and ``data:``
    images and fonts. Everything else falls to ``default-src 'none'``; ``base-uri`` and
    ``form-action`` do not fall back to it, so they are named."""
    source = Path(apps.__file__).resolve().parents[2] / "engine" / "html" / "outer_page_csp.json"
    directives = json.loads(source.read_text(encoding="utf-8"))["style-frame"]
    assert directives == {
        "default-src": ["'none'"], "script-src": ["'none'"], "style-src": ["'unsafe-inline'"],
        "img-src": ["data:"], "font-src": ["data:"], "base-uri": ["'none'"], "form-action": ["'none'"]}
    assert apps.style_frame_policy() == "; ".join(" ".join([n, *s]) for n, s in directives.items())
    assert '"' not in apps.style_frame_policy()


@pytest.mark.parametrize("name", [apps.GALLERY, apps.DECK_VIEWER])
def test_a_view_puts_the_style_frame_policy_first_in_a_style_frame(name: str) -> None:
    """``bridge.styleSlide`` gets the policy where the view is served, and puts it before the
    style's first character, after a doctype the document opens with. That it holds in a
    browser is in test_mcp_apps_view_style_frame_browser.py."""
    served = apps.view_html(name)
    policy = json.dumps(apps.style_frame_policy())
    assert (f"""var STYLE_FRAME_META = '<meta http-equiv="Content-Security-Policy" content="' + {policy} + '">';"""
            in served)
    assert r"var LEADING_DOCTYPE = /^[\t\n\f\r ]*<!doctype[^>]*>/i;" in served
    assert "frame.srcdoc = styleFrameDoc(parts.whole ? parts.slides[0]" in served


def test_the_deck_viewer_carries_the_style_frame_policy_in_its_bundle() -> None:
    """The deck viewer draws a style's slides with the deck surface (``ScaledFrame``), which
    opens each frame's document with its copy of the policy (``styleFrameDoc``,
    web-ui/src/deck-surface/ui/styleFrame.ts), so the built document holds it before it is
    served. That it holds in a browser is in test_mcp_apps_view_style_frame_browser.py (M2)."""
    built = (Path(apps.__file__).resolve().parent / "views" / "built" / f"{apps.DECK_VIEWER}.html").read_text(encoding="utf-8")
    assert apps.style_frame_policy() in built


def test_the_package_carries_the_view_policy() -> None:
    project = tomllib.loads(
        (Path(__file__).resolve().parents[1] / "sdpm" / "pyproject.toml").read_text(encoding="utf-8"))
    assert "outer_page_csp.json" in project["tool"]["setuptools"]["package-data"]["sdpm.engine.html"]


@pytest.mark.parametrize("name", [apps.GALLERY])
def test_a_view_is_served_with_what_every_view_shares(name: str) -> None:
    """A view is one document and cannot load a file, so the bridge, the stylesheet and the
    icons are files beside it that go in when it is served. Each view asks for each once.
    Of the palette it gets the colours it reads (tests/test_mcp_apps_view_tokens.py), not the
    file."""
    written = (_VIEWS / f"{name}.html").read_text(encoding="utf-8")
    served = apps.view_html(name)
    for placeholder, shared in apps._SHARED:
        assert written.count(placeholder) == 1, f"{name} asks for {shared} {written.count(placeholder)} times"
        assert placeholder not in served
        if shared != "tokens.css":
            # bridge.js with the style frames' policy filled in.
            text = (_VIEWS / shared).read_text(encoding="utf-8").replace(
                apps._STYLE_FRAME_MARK, json.dumps(apps.style_frame_policy()))
            assert text in served, f"{name} is served without {shared}"
    assert "__SDPM_" not in served


def test_no_shared_file_names_a_placeholder() -> None:
    """The shared files go in one after another, each into a document that already holds
    the ones before it. A placeholder written inside one of them, in a comment that names
    it, would be filled in as well: a stylesheet in the middle of the script."""
    for _, shared in apps._SHARED:
        text = (_VIEWS / shared).read_text(encoding="utf-8")
        for placeholder, _ in apps._SHARED:
            assert placeholder not in text, f"{shared} names {placeholder}"


@pytest.mark.parametrize("name", [apps.GALLERY])
def test_a_view_does_not_draw_the_shared_things_its_own_way(name: str) -> None:
    """The gallery had a stylesheet of its own, and its header, buttons and drop-downs were
    not the deck viewer's. What both views have is in base.css and nowhere else: a view that
    declares the palette, the page, the header or a button again has parted from the other."""
    own = (_VIEWS / f"{name}.html").read_text(encoding="utf-8").split("</style>")[0]
    for rule in (":root{", "html,body{", "\nheader{", "\nbutton{", "\nselect{",
                 "\n#settings-panel{", "\n#status{", "\n.doc{"):
        assert rule not in own, f"{name} declares {rule.strip()} itself"
        assert rule in "\n" + (_VIEWS / "base.css").read_text(encoding="utf-8"), rule


def test_every_icon_a_view_draws_is_one_it_carries() -> None:
    """An icon is a symbol in icons.svg that a view names; a name with no symbol draws
    nothing, and says nothing about it."""
    carried = set(re.findall(r'<symbol id="(i-[\w-]+)"', (_VIEWS / "icons.svg").read_text(encoding="utf-8")))
    assert carried
    for page in sorted(_VIEWS.glob("*.html")):
        drawn = set(re.findall(r'["#](i-[a-z][a-z-]*)"', page.read_text(encoding="utf-8")))
        assert drawn, f"{page.name} draws no icon"
        assert drawn <= carried, f"{page.name} draws {sorted(drawn - carried)}, which no symbol is"


def test_the_views_are_written_in_one_scale_of_sizes() -> None:
    """Four sizes of type, three weights, one radius for each step of the host's scale.

    The two views had nine sizes between them, with 12, 12.5 and 13 px side by side and one
    thing each at 10 and at 15; five weights, of which 600, 650 and 700 were all "bold"; and
    two fallbacks for the same step of the radius scale (4 and 5 px for sm, 6 and 8 for md),
    so which one a corner got depended on which rule drew it. None of it shows as a fault,
    and all of it is what makes a view look assembled. A size outside the list is a new
    size: add it here on purpose or use one that is there.
    """
    sizes, weights, corners = set(), set(), {}
    for file in sorted(_VIEWS.glob("*.css")) + sorted(_VIEWS.glob("*.html")):
        sheet = file.read_text(encoding="utf-8").split("<script>")[0]
        sizes |= {float(px) for px in re.findall(r"font-size:([0-9.]+)px", sheet)}
        sizes |= {float(px) for px in re.findall(r"font:([0-9.]+)px", sheet)}
        weights |= {int(weight) for weight in re.findall(r"font-weight:([0-9]+)", sheet)}
        for step, px in re.findall(r"var\(--border-radius-(sm|md|lg),([0-9]+)px\)", sheet):
            corners.setdefault(step, set()).add(int(px))
        # A radius written as a number is one the host's scale cannot reach. A pill and a
        # circle are shapes, not steps of it.
        own = set(re.findall(r"border-radius:([0-9.]+(?:px|%))", sheet))
        assert own <= {"999px", "50%"}, f"{file.name} rounds a corner by {sorted(own - {'999px', '50%'})}"
    assert sizes == {11, 12, 14, 20}, sorted(sizes)
    assert weights <= {400, 500, 600}, sorted(weights)
    assert corners == {"sm": {5}, "md": {8}, "lg": {10}}, corners


def test_the_package_carries_every_file_a_view_is_made_of() -> None:
    """An installed package holds only the data files its build names. A file here of a
    kind the build does not name is in the checkout and missing from the package, where
    the view cannot be served."""
    project = tomllib.loads(
        (Path(__file__).resolve().parents[1] / "sdpm" / "pyproject.toml").read_text(encoding="utf-8"))
    named = project["tool"]["setuptools"]["package-data"]["sdpm.tools.apps"]
    files = sorted(f"views/{one.name}" for one in _VIEWS.iterdir() if one.is_file())
    files += sorted(f"views/built/{one.name}" for one in _BUILT.iterdir() if one.is_file())
    assert {f"views/{shared}" for _, shared in apps._SHARED} <= set(files)
    assert {f"views/built/{apps.DECK_VIEWER}.html", f"views/built/{apps.DECK_VIEWER}.licenses.txt"} <= set(files)
    for file in files:
        assert any(fnmatch.fnmatch(file, pattern) for pattern in named), \
            f"{file} is not in the package: package-data names {named}"


def test_only_the_bridge_posts_messages() -> None:
    views = Path(apps.__file__).resolve().parent / "views"
    for page in views.glob("*.html"):
        assert "postMessage" not in page.read_text(encoding="utf-8"), page.name


def _reader(htmls: dict[str, str]):
    calls = []

    def read(names):
        calls.append(list(names))
        return {n: htmls[n] for n in names if n in htmls}

    return read, calls


def _style(body: str) -> str:
    return f"<html><head><style>.slide{{}}</style></head><body>\n{body}\n</body></html>"


@pytest.mark.parametrize("names", [[], ["a"] * 7, "a", None, [3], ["a", None]])
def test_style_previews_refuses_bad_arguments(names) -> None:
    read, calls = _reader({})
    with pytest.raises(ValueError):
        gallery.style_previews(names, read)
    assert not calls


def test_style_previews_reads_once_and_names_what_is_missing() -> None:
    read, calls = _reader({"a": _style('<div class="slide">1</div><div class="slide">2</div>')})
    got = gallery.style_previews(["a", "nope", "a"], read)
    assert calls == [["a", "nope"]]
    assert got["missing"] == ["nope"]
    assert len(got["previews"]["a"]["slides"]) == 2


def test_one_odd_name_costs_only_itself_its_preview(tmp_path) -> None:
    from sdpm.api import read_style_htmls

    (tmp_path / "a.html").write_text(_style('<div class="slide">a</div>'))
    (tmp_path / "社内標準.html").write_text(_style('<div class="slide">ours</div>'))
    (tmp_path.parent / "secret.html").write_text("outside")
    got = gallery.style_previews(["a", "../secret", "社内標準"], lambda n: read_style_htmls(n, [tmp_path]))
    assert set(got["previews"]) == {"a", "社内標準"}
    assert got["missing"] == ["../secret"]


def test_style_previews_draw_icons_through_the_given_loader() -> None:
    source = _style('<div class="slide"><svg class="icon"><use href="#t/x"/></svg></div>')
    read, _ = _reader({"a": source, "b": _style('<div class="slide">b</div>')})
    asked = []

    def load(ids):
        asked.append(set(ids))
        return {"t/x": ICON}

    got = gallery.style_previews(["a", "b"], read, load)

    assert asked == [{"t/x"}]
    assert '<symbol id="t/x" viewBox="0 0 24 24">' in got["previews"]["a"]["prelude"]
    assert got["previews"]["b"]["prelude"] == ""
    assert "<symbol" not in source  # the style itself stays reference-only
