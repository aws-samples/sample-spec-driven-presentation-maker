# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""MCP Apps (``io.modelcontextprotocol/ui``): sdpm's views, defined once for both servers.

The pure rules live here: what a client declared (``ui_capable``, ``declared``), which tools
a client sees (``model_listed``, ``listed``), and the view documents and their ``ui://``
URIs. No ``mcp`` import, no I/O beyond reading the bundled view files and the view's policy
(``engine/html/outer_page_csp.json``), and the rules never
raise. The views' operations are pure modules next to this one: ``gallery`` (style previews)
and ``deck`` (the deck viewer, with storage passed in as a ``DeckAccess``).

``register(mcp, ...)`` installs the wiring on an MCPServer (``binding.py``): the style
gallery on ``list_styles``; with a ``deck`` access, the deck viewer on ``check_specs`` (Outline
tab) and on ``show_deck`` (Slides tab, listed only to MCP Apps clients); the views as
resources, the app-only ``app_action`` tool, the ``tools/list`` filter and the extension in the
initialize capabilities. Both servers call it once, after their tools are registered. The
Local server also uses ``binding.caller_declared`` to leave out the ``sdpm open`` hint (such a
client shows decks itself).
"""

import functools
import hashlib
import json
import re
from collections.abc import Mapping
from pathlib import Path
from typing import Any

UI_EXTENSION = "io.modelcontextprotocol/ui"
APP_MIME = "text/html;profile=mcp-app"
# The per-request form of a client's declaration (MCP 2026-07-28 extensions).
CLIENT_CAPABILITIES_META = "io.modelcontextprotocol/clientCapabilities"
# The one tool only sdpm's views call (visibility ["app"]); its ``action`` selects the operation.
APP_TOOL = "app_action"
GALLERY = "style-gallery"
DECK_VIEWER = "deck-viewer"
# The model tool that only opens the deck viewer: a client that cannot show it is not offered it.
DECK_TOOL = "show_deck"
UI_ONLY_TOOLS = frozenset({APP_TOOL, DECK_TOOL})

_VIEWS = Path(__file__).resolve().parent / "views"
#: Where ``make views`` writes the documents it builds (``web-ui/scripts/build-views.mjs``).
_BUILT = _VIEWS / "built"
#: What every view shares, and the comment in a view's document each goes in at. A view is
#: one document and cannot load a file, so the shared parts are files here and are put into
#: the document when it is served.
#:
#: - ``bridge.js``: the MCP Apps protocol, and the controls the views have in common.
#: - ``base.css``: the look. The style gallery had a stylesheet of its own, written before
#:   the deck viewer's settled, and the two views of one server did not look like it: other
#:   buttons, another header, another type scale. One file is what keeps them from parting
#:   again.
#: - ``tokens.css``: the palette and the type, the Web UI's own (the default colour theme;
#:   ``globals.css`` reads a copy of it, ``make tokens``), which ``base.css`` draws with. A view
#:   gets the part of it that it reads (:func:`view_tokens`), not the file.
#: - ``icons.svg``: the icons, as symbols a view draws with ``<use href="#i-…">``.
_SHARED = (
    ("/*__SDPM_BRIDGE__*/", "bridge.js"),
    ("/*__SDPM_TOKENS__*/", "tokens.css"),
    ("/*__SDPM_BASE_CSS__*/", "base.css"),
    ("<!--__SDPM_ICONS__-->", "icons.svg"),
)
_TOKENS = "tokens.css"
_DECLARED = re.compile(r"^\s*(--[\w-]+)\s*:\s*(.+?)\s*;\s*$", re.M)
_READ = re.compile(r"var\(\s*(--(?:dark|light)-[\w-]+)")
#: Where a view takes its ``<meta>`` Content-Security-Policy (:func:`view_policy`), where
#: ``bridge.js`` takes the policy of the frames it shows a style in (:func:`style_frame_policy`,
#: a JS string literal), and the file that defines both.
_POLICY_MARK = "<!--__SDPM_CSP__-->"
_STYLE_FRAME_MARK = '"__SDPM_STYLE_FRAME_CSP__"'
_POLICY = Path(__file__).resolve().parents[2] / "engine" / "html" / "outer_page_csp.json"


def _declares_ui(extensions: Any) -> bool:
    return isinstance(extensions, Mapping) and isinstance(extensions.get(UI_EXTENSION), Mapping)


def ui_capable(client_params: Any) -> bool:
    """Whether the client declared MCP Apps in initialize (``capabilities.extensions``).

    ``client_params`` is the session's InitializeRequestParams (or None before initialize).
    The declaration is an object under ``extensions["io.modelcontextprotocol/ui"]``; an empty
    object counts.
    """
    return capabilities_declare_ui(getattr(client_params, "capabilities", None))


def capabilities_declare_ui(capabilities: Any) -> bool:
    """Whether client ``capabilities`` (a ClientCapabilities, or None) declare MCP Apps.
    mcp 1.x keeps ``extensions`` as an extra field of ClientCapabilities, mcp 2.x as a field
    of its own; both are read here."""
    try:
        if capabilities is None:
            return False
        extensions = getattr(capabilities, "extensions", None)
        if extensions is None:
            extra = getattr(capabilities, "model_extra", None)
            extensions = extra.get("extensions") if isinstance(extra, Mapping) else None
        return _declares_ui(extensions)
    except Exception:  # an unexpected object shape means "not declared"
        return False


def declared(client_params: Any, request_meta: Any = None) -> bool:
    """Whether the caller declared MCP Apps, in initialize or in this request's ``_meta``.

    ``request_meta`` is the request's ``_meta`` (a pydantic ``RequestParams.Meta`` or a
    mapping); the declaration sits at ``_meta["io.modelcontextprotocol/clientCapabilities"]
    ["extensions"]["io.modelcontextprotocol/ui"]``. A stateless server (the remote one) keeps
    no initialize params, so the per-request form is the only one it can see.
    """
    if ui_capable(client_params):
        return True
    try:
        if isinstance(request_meta, Mapping):
            capabilities = request_meta.get(CLIENT_CAPABILITIES_META)
        else:
            extra = getattr(request_meta, "model_extra", None)
            capabilities = extra.get(CLIENT_CAPABILITIES_META) if isinstance(extra, Mapping) else None
        return isinstance(capabilities, Mapping) and _declares_ui(capabilities.get("extensions"))
    except Exception:  # an unexpected object shape means "not declared"
        return False


def model_listed(tool_meta: Any) -> bool:
    """Whether a tool is for the model: True unless ``_meta.ui.visibility`` leaves out ``"model"``."""
    ui = tool_meta.get("ui") if isinstance(tool_meta, Mapping) else None
    visibility = ui.get("visibility") if isinstance(ui, Mapping) else None
    return not isinstance(visibility, list) or "model" in visibility


def listed(name: Any, tool_meta: Any, declared: bool) -> bool:
    """Whether ``tools/list`` shows a tool: every tool to a client that declared MCP Apps,
    otherwise the model's tools except the ones that only serve a view (``UI_ONLY_TOOLS``)."""
    if declared:
        return True
    return model_listed(tool_meta) and not (isinstance(name, str) and name in UI_ONLY_TOOLS)


def view_tokens(tokens_css: str, document: str) -> str:
    """The part of ``tokens_css`` that ``document`` draws with, as one ``:root`` rule.

    ``tokens.css`` holds every colour the Web UI uses, twice; a view reads a few of them. The
    rule keeps ``--font-ja`` and each ``--dark-NAME`` / ``--light-NAME`` declaration that the
    document reads as ``var(--dark-NAME)`` / ``var(--light-NAME)``, in the file's order.
    """
    read = set(_READ.findall(document))
    declared = _DECLARED.findall(re.sub(r"/\*.*?\*/", "", tokens_css, flags=re.S))
    return ":root{" + ";".join(f"{name}:{value}" for name, value in declared if name == "--font-ja" or name in read) + "}"


def _view_file(name: str) -> Path:
    """The document of view ``name``: ``views/<name>.html`` when there is one (the style
    gallery), else the one ``make views`` wrote, ``views/built/<name>.html`` (the deck viewer)."""
    own = _VIEWS / f"{name}.html"
    if not own.is_file():
        return _BUILT / f"{name}.html"
    return own


@functools.lru_cache(maxsize=None)
def view_html(name: str) -> str:
    """The view document (:func:`_view_file`) with the shared parts put in.

    The deck viewer is the Web UI's deck surface, built by ``make views`` into
    ``views/built/deck-viewer.html``; the style gallery is written by hand here. A view is one
    document (it cannot load files), so each shared file goes in at its placeholder comment
    (:data:`_SHARED`), its policy at ``<!--__SDPM_CSP__-->`` and the style frames' policy at
    ``"__SDPM_STYLE_FRAME_CSP__"`` (in ``bridge.js``). A view
    that leaves a placeholder out simply does not get that part. The palette goes in last,
    and only the colours the finished document reads (:func:`view_tokens`).
    """
    html = _view_file(name).read_text(encoding="utf-8")
    tokens_mark = next(placeholder for placeholder, shared in _SHARED if shared == _TOKENS)
    for placeholder, shared in _SHARED:
        if shared != _TOKENS and placeholder in html:
            html = html.replace(placeholder, (_VIEWS / shared).read_text(encoding="utf-8"))
    if _POLICY_MARK in html:
        html = html.replace(_POLICY_MARK, f'<meta http-equiv="Content-Security-Policy" content="{view_policy()}">')
    html = html.replace(_STYLE_FRAME_MARK, json.dumps(style_frame_policy()))
    if tokens_mark in html:
        html = html.replace(tokens_mark, view_tokens((_VIEWS / _TOKENS).read_text(encoding="utf-8"), html))
    return html


def view_policy() -> str:
    """The view's own Content-Security-Policy (``mcp-view`` in ``engine/html/outer_page_csp.json``).

    It holds on every host, also one that gives the view no policy: a block (a ``srcdoc``
    frame, which inherits it) loads nothing from the network and cannot send its frame to
    another site, a complete document from an import included. A host's own policy still
    applies on top of it.
    """
    return _policy("mcp-view")


def style_frame_policy() -> str:
    """The policy of a frame that shows a style's HTML (``style-frame`` in
    ``engine/html/outer_page_csp.json``), which ``bridge.styleSlide`` puts first in the frame's
    document (the style gallery): no script and no request, whatever the style holds. The deck
    viewer, built from the Web UI's deck surface, and the Web UI's style frames carry the same
    policy (``web-ui/src/deck-surface/ui/styleFrame.ts``)."""
    return _policy("style-frame")


def _policy(entry: str) -> str:
    directives = json.loads(_POLICY.read_text(encoding="utf-8"))[entry]
    return "; ".join(" ".join([name, *sources]) for name, sources in directives.items())


def view_uri(name: str) -> str:
    """``ui://sdpm/<name>-<hash>.html``: hosts cache a view by URI, so every change is a new one."""
    digest = hashlib.sha256(view_html(name).encode("utf-8")).hexdigest()[:12]
    return f"ui://sdpm/{name}-{digest}.html"


def register(
    mcp: Any, *, read_styles: Any = None, load_icons: Any = None, deck: Any = None,
    list_styles: Any = None, list_templates: Any = None,
) -> None:
    """Install sdpm's MCP Apps wiring on an MCPServer (see ``binding.register``)."""
    from .binding import register as _register

    _register(
        mcp, read_styles=read_styles, load_icons=load_icons, deck=deck,
        list_styles=list_styles, list_templates=list_templates,
    )
