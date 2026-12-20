# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""MCPServer wiring for sdpm's MCP Apps views (mcp 2.x). The rules come from the package.

What ``register`` installs on a server whose tools are already registered:

- ``_meta.ui.resourceUri`` (and the older flat ``ui/resourceUri``) on ``list_styles``, so a host
  that shows MCP Apps renders its result as the style gallery
- with a ``deck`` access (``deck.DeckAccess``): the deck viewer on ``check_specs`` (it opens on
  the Outline tab; the result itself is unchanged) and ``show_deck`` (it opens on Slides)
- the views as ``ui://`` resources (``text/html;profile=mcp-app``; no ``csp`` key, so the spec's
  default CSP applies and the views fetch nothing; the deck viewer also carries its own
  ``<meta>`` policy, ``apps.view_policy``, for a host that applies none)
- ``app_action``, the one tool the views call (``visibility: ["app"]``). Its ``open`` action
  (the deck's built file or folder, opened on the user's machine) is in its schema only when
  the deck access opens files (``DeckAccess.opens``, the Local server). Every action's rules
  (what it checks, what it returns) are in ``deck`` and ``gallery``; this module only names
  the arguments and passes them on
- a ``tools/list`` that leaves out ``app_action`` and ``show_deck`` unless the caller declared
  MCP Apps. ``tools/call`` is not gated: a host may call for its view without declaring
- ``extensions["io.modelcontextprotocol/ui"]`` in the initialize capabilities
"""

import asyncio
import os
from typing import Annotated, Any, Literal

from mcp import types
from pydantic import Field

from sdpm.tools import apps
from sdpm.tools.apps import deck as _deck
from sdpm.tools.apps import gallery

_ACTIONS = (
    "style_previews", "deck", "art_direction", "slide_preview", "slide_blocks", "submit_review", "outline_edit",
    "save_outline", "styles", "templates",
)
# Offered only with a deck access that opens files (``DeckAccess.opens``: the Local server).
_OPEN = "open"
# A host that declared MCP Apps lists this text, so it stays within the ceiling every tool
# description has (tests/test_mcp_apps_servers.py); a new action rewrites lines, not adds one.
_DESCRIPTION = """Data for sdpm's MCP Apps views; only the views call it.
style_previews: named styles cut into slides.
deck: brief, outline, check result, slide list.
art_direction: the deck's style, cut into slides.
slide_preview: one slide as SVG parts, else a JPEG.
slide_blocks: one slide's HTML blocks and boxes.
submit_review: save comments as reviews/<id>.json; returns the chat message.
outline_edit: an outline diff; writes nothing.
save_outline: write specs/outline.md.
styles, templates: what can be chosen."""
_OPEN_DESCRIPTION = "\nopen: open the deck's built file or folder (target)."


def caller_declared(request_context: Any) -> bool:
    """Whether the caller of this request declared MCP Apps: in initialize, in the
    connection's capabilities (a 2026-07-28 request declares them in its envelope) or in
    the request's ``_meta``. ``request_context`` is the SDK's ``ServerRequestContext`` (a
    tool's ``ctx.request_context``); None (outside a request) means not declared."""
    session = getattr(request_context, "session", None)
    if session is None:
        return False
    return apps.capabilities_declare_ui(getattr(session, "client_capabilities", None)) or apps.declared(
        getattr(session, "client_params", None), getattr(request_context, "meta", None)
    )


def _install_list_filter(mcp: Any) -> None:
    unfiltered = mcp.list_tools

    async def list_tools(declared: bool = False) -> list[types.Tool]:
        listed = await unfiltered()
        return [t for t in listed if apps.listed(t.name, t.meta, declared)]

    async def handle_list_tools(ctx: Any, params: types.PaginatedRequestParams | None) -> types.ListToolsResult:
        return types.ListToolsResult(tools=await list_tools(caller_declared(ctx)))

    list_tools.__doc__ = unfiltered.__doc__
    # MCPServer's own tools/list handler has no request context to read the declaration
    # from; replace it, and the method (outside a request nobody declared).
    mcp.list_tools = list_tools
    mcp._lowlevel_server.add_request_handler("tools/list", types.PaginatedRequestParams, handle_list_tools)


def _install_capability(mcp: Any) -> None:
    # The SEP-2133 extension map the initialize (and server/discover) capabilities carry.
    mcp._lowlevel_server.extensions[apps.UI_EXTENSION] = {"mimeTypes": [apps.APP_MIME]}


def _text(text: str, payload: dict, meta: dict[str, Any] | None = None) -> types.CallToolResult:
    return types.CallToolResult(
        content=[types.TextContent(type="text", text=text)], structured_content=payload, meta=meta
    )


# What every view's ui:// resource says of itself (resources/list and the resources/read
# content item). prefersBorder False: a view paints the host's primary background when the
# host sends one and no ground at all when it does not (base.css), so the host's own page
# shows through and a bordered card around it would be the only seam left. A host that
# draws a frame regardless is unaffected. availableDisplayModes: both views work inline and
# fill a full screen; the views also say so in ui/initialize (appCapabilities), the older
# place, which a host may still read.
_RESOURCE_UI: dict[str, Any] = {"ui": {"prefersBorder": False, "availableDisplayModes": ["inline", "fullscreen"]}}


def _view(mcp: Any, name: str, doc: str, built: bool = False) -> str:
    """Register view ``name``'s document (``apps.view_html(name, built)``) as its ``ui://``
    resource; return the URI."""
    uri = apps.view_uri(name, built)

    def view() -> str:
        return apps.view_html(name, built)

    view.__doc__ = doc
    mcp.resource(uri, name=name, mime_type=apps.APP_MIME, meta=_RESOURCE_UI)(view)
    return uri


def _ui_meta(uri: str) -> dict[str, Any]:
    return {"ui": {"resourceUri": uri}, "ui/resourceUri": uri}


def _register_deck_viewer(mcp: Any, access: _deck.DeckAccess) -> None:
    checking = mcp._tool_manager.get_tool("check_specs")
    if checking is None:
        raise RuntimeError("register MCP Apps after check_specs")
    # SDPM_DECK_VIEWER=surface serves the generated deck viewer (views/built/, make views)
    # instead of the hand-written one. Read here, at registration only: set it before the
    # server starts. PR 8 removes it with the hand-written view.
    built = os.environ.get("SDPM_DECK_VIEWER") == "surface"
    uri = _view(mcp, apps.DECK_VIEWER, "The deck viewer (a template: the deck comes from app_action).", built)
    checking.meta = {**(checking.meta or {}), **_ui_meta(uri)}

    async def show_deck(
        deck_id: Annotated[str, Field(description="Deck ID (the deck_id init_deck_workspace returned).")],
    ) -> types.CallToolResult:
        """Show the deck to the user in the chat: Brief, Art direction, Outline and Slides tabs, with
        each slide's preview. The user's slide comments (saved to reviews/<id>.json), outline edits
        (a diff for you to apply) and confirmations arrive as their next message.
        """
        deck_id = _deck._deck_id(deck_id)
        await asyncio.to_thread(access.open, deck_id, False)
        # The view is named on the result as well as on the tool's declaration. SEP-1865 puts
        # the association on the declaration only, so this is a hint outside the spec: a host
        # that follows the spec ignores it, and Kiro Crew's gateway reads it (it looks at
        # ``result._meta.ui.resourceUri`` before the declaration it harvested). It is here
        # because a declaration reaches a host once, when it lists the tools: a host that has
        # reconnected to this server since then holds none, and this tool does nothing but
        # open the view, so the call is lost. ``_meta`` is where MCP puts what a peer may
        # ignore, so a host without this behaviour is unaffected.
        return _text(
            f"The deck viewer shows {deck_id} to the user; their comments and edits arrive as their next message.",
            {"deck_id": deck_id, "tab": "slides"},
            _ui_meta(uri),
        )

    mcp.tool(name=apps.DECK_TOOL, meta=_ui_meta(uri))(show_deck)


def register(
    mcp: Any, *, read_styles: Any = None, load_icons: Any = None, deck: Any = None,
    list_styles: Any = None, list_templates: Any = None,
) -> None:
    """Install the MCP Apps wiring. ``read_styles(names) -> {name: html}`` and
    ``load_icons(ids) -> {id: svg bytes}`` default to the local files and catalog; ``deck``
    (a ``DeckAccess``) adds the deck viewer, which a server without it does not offer.
    ``list_styles()`` and ``list_templates()`` return what the server's tools of those names
    return (the caller's own list on a server with users) and default to the local ones."""
    if read_styles is None:
        from sdpm.api import read_style_htmls as read_styles
    if list_styles is None:
        from sdpm.tools import list_styles
    if list_templates is None:
        from sdpm.tools import list_templates

    listing = mcp._tool_manager.get_tool("list_styles")
    if listing is None:
        raise RuntimeError("register MCP Apps after list_styles")
    uri = _view(mcp, apps.GALLERY, "The style gallery view (a template: the styles come from the list_styles result).")
    listing.meta = {**(listing.meta or {}), **_ui_meta(uri)}
    access = deck
    if access is not None:
        _register_deck_viewer(mcp, access)
    opens = access is not None and access.opens
    actions = Literal[(*_ACTIONS, _OPEN) if opens else _ACTIONS]  # type: ignore[valid-type]

    async def app_action(
        action: Annotated[actions, Field(description="Operation; see the tool description.")],
        names: Annotated[
            list[str],
            Field(description=f"Style names for style_previews, 1 to {gallery.MAX_NAMES}.", max_length=gallery.MAX_NAMES),
        ] = [],  # noqa: B006 (MCPServer copies defaults); not Optional: hosts that validate view calls reject anyOf
        deck_id: Annotated[str, Field(description="Deck for the deck actions: the deck_id the deck tools take.")] = "",
        slug: Annotated[str, Field(description="Slide for slide_preview and slide_blocks.")] = "",
        review: Annotated[
            dict[str, Any], Field(description="Change request for submit_review: {note, comments}."),
        ] = {},  # noqa: B006 (MCPServer copies defaults)
        # The schema's ceiling is the larger of the two actions' (characters; save_outline
        # counts bytes, outline_edit its own MAX_TEXT), and each action checks its own.
        base: Annotated[
            str,
            Field(description="Outline as loaded, for outline_edit and save_outline.", max_length=_deck.MAX_OUTLINE_BYTES),
        ] = "",
        text: Annotated[
            str,
            Field(description="Outline as edited, for outline_edit and save_outline.", max_length=_deck.MAX_OUTLINE_BYTES),
        ] = "",
        target: Annotated[
            Literal[_deck.OPEN_TARGETS], Field(description="For open: the deck's built file, or its folder."),  # type: ignore[valid-type]
        ] = "file",
    ) -> types.CallToolResult:
        if action == "style_previews":
            payload = await asyncio.to_thread(gallery.style_previews, names, read_styles, load_icons)
            return _text(f"{len(payload['previews'])} style previews", payload)
        # Neither touches a deck, so a server without the deck viewer answers them too.
        if action == "styles":
            payload = await asyncio.to_thread(lambda: gallery.styles_listing(list_styles()))
            return _text(f"{len(payload['styles'])} styles", payload)
        if action == "templates":
            payload = await asyncio.to_thread(lambda: gallery.templates_listing(list_templates()))
            return _text(f"{len(payload['templates'])} templates", payload)
        if access is None:
            raise ValueError("the deck viewer is not available here")
        if action == "deck":
            payload = await asyncio.to_thread(_deck.deck_view, deck_id, access)
            return _text(f"deck {payload['deck_id']}: {len(payload['slides'])} slides", payload)
        if action == "art_direction":
            payload = await asyncio.to_thread(_deck.art_direction, deck_id, access, load_icons)
            return _text(f"art direction: {len(payload.get('slides', []))} sample slides", payload)
        if action == "slide_preview":
            payload = await asyncio.to_thread(_deck.slide_preview, deck_id, slug, access)
            return _text(f"preview of {payload['slug']}", payload)
        if action == "slide_blocks":
            payload = await asyncio.to_thread(_deck.slide_blocks, deck_id, slug, access)
            return _text(f"{len(payload['blocks'])} HTML blocks of {payload['slug']}", payload)
        if action == "submit_review":
            payload = await asyncio.to_thread(_deck.submit_review, deck_id, review, access)
            return _text(f"review {payload['id']} saved", payload)
        if action == "save_outline":
            payload = await asyncio.to_thread(_deck.save_outline, deck_id, base, text, access)
            return _text(f"outline saved ({payload['bytes']} bytes)", payload)
        if action == _OPEN:
            payload = await asyncio.to_thread(_deck.open_target, deck_id, target, access)
            return _text(f"opened {payload['name']}", payload)
        # outline_edit (the Literal refuses anything else)
        payload = await asyncio.to_thread(_deck.outline_edit, deck_id, base, text, access)
        return _text("outline edit", payload)

    description = _DESCRIPTION + (_OPEN_DESCRIPTION if opens else "")
    mcp.tool(name=apps.APP_TOOL, description=description, meta={"ui": {"visibility": ["app"]}})(app_action)
    _install_list_filter(mcp)
    _install_capability(mcp)
