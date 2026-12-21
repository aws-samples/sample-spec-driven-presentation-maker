# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""MCP Streamable HTTP server for Amazon Bedrock AgentCore Runtime (main entry point).

Security: AWS manages infrastructure security. You manage access control,
data classification, and IAM policies. See SECURITY.md for details.

Hosts all spec-driven-presentation-maker tools as MCP tools on 0.0.0.0:8000/mcp.
user_id is extracted from the Runtime-injected HTTP header.

Storage backend: AwsStorage (Amazon DynamoDB + S3) by default.
To use a custom backend, replace AwsStorage with your Storage ABC implementation.
"""

import contextlib
import contextvars
import json
import logging
import os
import threading
import re
import sys
import time
from contextvars import ContextVar
from pathlib import Path
from typing import Annotated, Any, Literal

# Add sdpm/ (skill root) to sys.path so the engine is importable
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent / "sdpm"))

import boto3  # noqa: E402
from pydantic import Field  # noqa: E402
from boto_config import LONG_CALL, SHORT_API  # noqa: E402
from mcp.server.mcpserver import MCPServer  # noqa: E402

from shared.authz import authorize, readable_deck_ids  # noqa: E402
from shared import org_pack, user_library  # noqa: E402
from shared.session_owner import ProcessOwner, belongs_to, is_owner_prefixed, sub_from_jwt  # noqa: E402
from storage.aws import AwsStorage  # noqa: E402
from tools import assets, reference, preview, generate  # noqa: E402
from tools import sandbox as sandbox_mod  # noqa: E402
from tools import template as template_mod  # noqa: E402
from tools import init as init_mod  # noqa: E402
from tools import code_block as code_block_mod  # noqa: E402

from sdpm import tools as contract  # noqa: E402
from sdpm.tools import tool_errors  # noqa: E402
from sdpm.tools import tool_results  # noqa: E402
from sdpm.knowledge import layers  # noqa: E402

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
logger = logging.getLogger("sdpm.mcp")

# --- MCP Server Instructions ---
#
# Cloud clients already carry transport-specific wiring, so this entry stays
# shorter than the interactive local instructions.
_INSTRUCTIONS = """sdpm makes slide decks (PPTX or HTML). Start any slide work with \
start_presentation; it says what to do next. Read and write deck files only through \
run_python.
"""

mcp = MCPServer(
    "spec-driven-presentation-maker",
    instructions=_INSTRUCTIONS,
)
tool_errors.install(mcp)
tool_results.install(mcp)

# Transport settings live on the app (mcp 2.x), built in __main__. ``host="0.0.0.0"`` is the
# address uvicorn binds inside the AgentCore Runtime container (unchanged from mcp 1.x); the
# SDK also reads it to decide on DNS-rebinding protection, which it enables only for a
# loopback host, so the app keeps accepting the Runtime's Host header as before. The
# Runtime's JWT authorizer authenticates callers; _CaptureHeadersMiddleware binds a session
# to its owner.
_HTTP_APP_OPTIONS = {"host": "0.0.0.0", "stateless_http": True}


def _run_in_background(target, *, name: str) -> None:
    """Start ``target`` on a daemon thread, in a copy of the caller's context (its
    ``assets_dir_scope``). Tests patch this to run inline."""
    threading.Thread(target=contextvars.copy_context().run, args=(target,), name=name, daemon=True).start()


# Background work that get_preview may need to wait for. Keyed by deck so a
# composer asking for previews right after run_python (same session, same
# process) blocks until its previews are on S3 instead of seeing a stale or
# missing image. Entries are removed when the task finishes.
_pending_previews: dict[str, set[threading.Event]] = {}
_pending_lock = threading.Lock()
# deck → slug → highest build rev whose background preview of that slug failed. get_preview
# says so when the preview it serves is older than that build.
_unrefreshed_previews: dict[str, dict[str, int]] = {}


def _record_unrefreshed_previews(deck_id: str, slugs, rev: int) -> None:
    with _pending_lock:
        failed = _unrefreshed_previews.setdefault(deck_id, {})
        for slug in slugs:
            failed[slug] = max(rev, failed.get(slug, rev))


def _register_pending_preview(deck_id: str) -> threading.Event:
    ev = threading.Event()
    with _pending_lock:
        _pending_previews.setdefault(deck_id, set()).add(ev)
    return ev


def _clear_pending_preview(deck_id: str, ev: threading.Event) -> None:
    ev.set()
    with _pending_lock:
        evs = _pending_previews.get(deck_id)
        if evs:
            evs.discard(ev)
            if not evs:
                _pending_previews.pop(deck_id, None)


def _wait_for_pending_previews(deck_id: str, timeout: float = 90.0) -> None:
    deadline = time.monotonic() + timeout
    while True:
        with _pending_lock:
            evs = list(_pending_previews.get(deck_id, ()))
        if not evs:
            return
        for ev in evs:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                logger.warning("get_preview: background previews for %s still running after %.0fs", deck_id, timeout)
                return
            ev.wait(remaining)


def offloaded_tool(fn):
    """Register ``fn`` as an MCP tool that runs in a worker thread.

    mcp 1.x called synchronous tool functions directly on the event loop, so a
    tool that spends a minute in LibreOffice stalled every other request on
    this server — including AgentCore's ``/ping`` health check, which then
    marks the session unhealthy and terminates it mid-run. Offloading keeps
    the loop free (mcp 2.x offloads sync tools itself; the explicit offload keeps the
    behaviour independent of that). ``asyncio.to_thread`` copies the current contextvars, so
    the per-request headers (user id) remain visible inside the tool.

    The original function is returned unchanged so it stays callable (and
    testable) as a plain function.
    """
    import asyncio
    import functools
    import inspect

    async def _runner(**kwargs):
        return await asyncio.to_thread(functools.partial(fn, **kwargs))

    _runner.__name__ = fn.__name__
    _runner.__qualname__ = fn.__qualname__
    _runner.__doc__ = fn.__doc__
    _runner.__signature__ = inspect.signature(fn)  # MCPServer reads the schema from this
    _runner.__annotations__ = dict(getattr(fn, "__annotations__", {}))
    mcp.tool()(_runner)
    return fn


# --- HTTP Request ContextVar (for extracting user_id from Runtime header) ---
_current_request_headers: ContextVar[dict] = ContextVar("_current_request_headers", default={})


# --- LibreOffice warm-up, once per process ---
#
# AgentCore Runtime platform V2 restores every microVM from a snapshot, and the
# restored root filesystem is lazily fetched: the first read of each file is
# slow (measured 2026-09-20: reading LibreOffice's 166 MB of .so took 2-16 s,
# the first `soffice --version` 13.5 s, the first conversion 20 s more — about
# 60 s in total; the second run 3 s). Warming before the snapshot does not help
# because the page cache is not restored, so after a restore one background
# conversion of a blank template touches the files a real conversion needs,
# well before the composer reaches its first run_python.
#
# The warm-up starts once the client has gone quiet: no client request (a POST
# carrying an Mcp-Session-Id) has been in flight for _WARMUP_QUIET_S. The agent
# always sends that header; the platform's health check (a PingRequest POST about
# every 2 s, also while the snapshot is built) sends none and is ignored. Starting
# from those pings made the warm-up compete with the agent's initialize,
# tools/list and start_presentation for the lazily fetched disk and the CPU (dev,
# 2026-11-03: start_presentation on a new session 0.5-30 s with it, 0.7 s
# without). On the orchestrator's session those three requests follow each other
# within about a second, so the warm-up starts after start_presentation, while the
# model runs. A composer group's session (`<sid>-gN`, its own microVM) gets only
# initialize and tools/list before the composer's first tool call (11-129 s later
# on dev, 2026-11-03), usually a run_python that renders; its start_composing goes
# to the orchestrator's session. One successful run per process is enough,
# since the page cache lasts as long as the microVM; after a failed run the next
# quiet period tries again. Nothing runs before the snapshot, so every restored
# microVM starts from "pending".

_warmup_lock = threading.Lock()
_warmup_state = "pending"  # "pending" -> "running" -> "done" (back to "pending" when a run fails)
_WARMUP_QUIET_S = 3.0
# Event loop only (the middleware): client requests in flight, and the pending quiet-period timer.
_client_requests_in_flight = 0
_warmup_timer = None


def _soffice_warm_up() -> None:
    global _warmup_state
    import shutil
    import subprocess
    import tempfile

    done = False
    try:
        from sdpm.config import TEMPLATES_DIR

        sample = TEMPLATES_DIR / "blank-light.pptx"
        if not shutil.which("soffice") or not sample.exists():
            done = True  # nothing to warm on this image
            return
        t0 = time.monotonic()
        with tempfile.TemporaryDirectory() as tmp:
            # The profile goes in -env:UserInstallation, not in HOME, for the same reason as
            # every other soffice call here (sdpm.engine.preview.backend._make_cmd): an empty
            # HOME hides the user's fonts. It also lets the warm-up prime the font cache that
            # the real exports will read, instead of one it throws away.
            r = subprocess.run(
                ["soffice", "--headless", f"-env:UserInstallation={Path(tmp).resolve().as_uri()}",
                 "--convert-to", "pdf", "--outdir", tmp, str(sample)],
                capture_output=True, timeout=180, check=False,
            )
        logger.info("soffice warm-up took %.1fs rc=%s", time.monotonic() - t0, r.returncode)
        done = r.returncode == 0
    except Exception as e:  # noqa: BLE001 - best effort, never affects requests
        logger.warning("soffice warm-up failed: %s", e)
    finally:
        with _warmup_lock:
            _warmup_state = "done" if done else "pending"


def _start_soffice_warm_up_once() -> None:
    """Start the background warm-up unless it is running or already succeeded in this process."""
    global _warmup_state
    if os.environ.get("SDPM_SKIP_SOFFICE_WARMUP"):
        return
    with _warmup_lock:
        if _warmup_state != "pending":
            return
        _warmup_state = "running"
    _run_in_background(_soffice_warm_up, name="soffice-warmup")


def _client_request_started() -> None:
    """(event loop) A client request arrived: the client is not quiet."""
    global _client_requests_in_flight, _warmup_timer
    _client_requests_in_flight += 1
    if _warmup_timer is not None:
        _warmup_timer.cancel()
        _warmup_timer = None


def _client_request_finished() -> None:
    """(event loop) A client request has been answered: start the quiet-period timer if none is in flight."""
    global _client_requests_in_flight, _warmup_timer
    import asyncio

    _client_requests_in_flight -= 1
    if _client_requests_in_flight == 0 and _warmup_state == "pending":
        _warmup_timer = asyncio.get_running_loop().call_later(_WARMUP_QUIET_S, _client_quiet)


def _client_quiet() -> None:
    global _warmup_timer
    _warmup_timer = None
    _start_soffice_warm_up_once()


# --- Session ownership ---
#
# A session is admitted only for its owner (shared/session_owner.py). An
# owner-prefixed id must carry the prefix of the token's user; ids of other
# formats are admitted under the process binding alone. Every deck operation
# still goes through _check_deck_access.

_process_owner = ProcessOwner()
_SESSION_HEADERS = ("mcp-session-id", "x-amzn-bedrock-agentcore-runtime-session-id")


def _session_refusal(headers: dict) -> str | None:
    """Return the refused session id (or ``"-"``) when the request may not proceed, else None."""
    auth = headers.get("authorization")
    if auth is None:
        return None  # platform health checks; every data tool requires the JWT itself
    token = auth[7:].strip() if auth.lower().startswith("bearer ") else ""
    sub = sub_from_jwt(token)
    if not sub:
        return "-"
    for name in _SESSION_HEADERS:
        session_id = headers.get(name)
        if session_id and is_owner_prefixed(session_id) and not belongs_to(session_id, sub):
            return session_id
    if not _process_owner.claim(sub):
        return headers.get("mcp-session-id") or "-"
    return None


async def _send_forbidden(send) -> None:  # type: ignore
    await send({
        "type": "http.response.start",
        "status": 403,
        "headers": [(b"content-type", b"application/json")],
    })
    await send({"type": "http.response.body", "body": b'{"error": "forbidden"}'})


class _CaptureHeadersMiddleware:
    """Raw ASGI middleware to capture HTTP headers into a ContextVar.

    Compatible with streaming responses (unlike BaseHTTPMiddleware). It also
    counts client requests in flight for the LibreOffice warm-up's quiet period.
    """

    def __init__(self, app):  # type: ignore
        """Wrap an ASGI app.

        Args:
            app: The ASGI application to wrap.
        """
        self.app = app

    async def __call__(self, scope, receive, send):  # type: ignore
        """Capture headers from HTTP requests into ContextVar."""
        if scope["type"] == "http":
            headers = {k.decode(): v.decode() for k, v in scope.get("headers", [])}
            refused = _session_refusal(headers)
            if refused is not None:
                logger.warning("Session refused for session %s", refused[:12])
                await _send_forbidden(send)
                return
            client = scope.get("method") == "POST" and "mcp-session-id" in headers
            if client:
                _client_request_started()
            token = _current_request_headers.set(headers)
            try:
                await self.app(scope, receive, send)
            finally:
                _current_request_headers.reset(token)
                if client:
                    _client_request_finished()
        else:
            await self.app(scope, receive, send)


# --- Storage backend (swap this to use a custom implementation) ---

_region = os.environ.get("AWS_DEFAULT_REGION", "us-east-1")
_table_name = os.environ.get("DECKS_TABLE", "")
_pptx_bucket = os.environ.get("PPTX_BUCKET", "")
_resource_bucket = os.environ.get("RESOURCE_BUCKET", "")
_kb_id = os.environ.get("KB_ID", "")
_kb_ssm_param = os.environ.get("KB_SSM_PARAM", "")
_vector_bucket_name = os.environ.get("VECTOR_BUCKET_NAME", "")
_vector_index_name = os.environ.get("VECTOR_INDEX_NAME", "")

if not _table_name:
    raise ValueError("DECKS_TABLE environment variable is required")
if not _pptx_bucket:
    raise ValueError("PPTX_BUCKET environment variable is required")
if not _resource_bucket:
    raise ValueError("RESOURCE_BUCKET environment variable is required")

# Clients are built lazily inside the first request (see AwsStorage) so the
# platform V2 snapshot taken after startup holds no boto3 connection state.
_storage = AwsStorage(
    table_factory=lambda: boto3.resource("dynamodb", region_name=_region, config=SHORT_API).Table(_table_name),
    s3_factory=lambda: boto3.client("s3", region_name=_region, config=SHORT_API),
    pptx_bucket=_pptx_bucket,
    resource_bucket=_resource_bucket,
)


def _register_browser_source() -> None:
    """The HTML browser check runs in AgentCore Browser here (the image has no Chrome).

    Only the source is registered; its boto3 client is built on the first check.
    """
    from sdpm.engine.html.browser import register_browser_source
    from tools.agentcore_browser import make_source

    register_browser_source(make_source(_region))


_register_browser_source()

def _get_user_id() -> str:
    """Extract user ID from JWT sub claim in Authorization header.

    Amazon Bedrock AgentCore Runtime validates the JWT and passes it through via
    requestHeaderAllowlist. We decode without signature verification
    since Runtime has already validated the token.

    Returns:
        User ID string (JWT sub claim).

    Raises:
        ValueError: If Authorization header is missing or JWT has no sub.
    """
    headers = _current_request_headers.get()
    auth = headers.get("authorization", "")
    if auth.lower().startswith("bearer "):
        import base64

        token = auth[7:].strip()
        try:
            payload = token.split(".")[1]
            payload += "=" * (4 - len(payload) % 4)
            claims = json.loads(base64.urlsafe_b64decode(payload))
            sub = claims.get("sub", "")
            if sub:
                return sub
        except (IndexError, ValueError, json.JSONDecodeError):
            pass
    logger.warning("User ID extraction failed — missing or invalid JWT")
    raise ValueError("User ID not found. Provide a valid JWT Bearer token.")


_MCP_SESSION_ID_MAX = 256


def _request_mcp_session_id() -> str | None:
    """The request's ``Mcp-Session-Id`` as sent, or None when absent or oversized.

    Recorded on a new deck as a fact of this transport; what the id means to the
    client (for the Web UI, its chat session) is the client side's business.
    An owner-prefixed id has already been checked against the caller by
    ``_session_refusal``.
    """
    value = _current_request_headers.get().get("mcp-session-id", "")
    return value if 0 < len(value) <= _MCP_SESSION_ID_MAX else None


def _log_safe(value: str) -> str:
    """``value`` for one log line, with control and non-ASCII characters escaped.

    A deck_id comes from the caller (the model, or an MCP Apps view): a line break in it
    would start a log line of the caller's own wording.
    """
    return value.encode("unicode_escape").decode("ascii")


def _check_deck_access(deck_id: str, action: str = "read") -> None:
    """Verify current user has permission for the specified action on the deck.

    Args:
        deck_id: Deck identifier to check.
        action: The operation being attempted (must be a key in DEFAULT_PERMISSIONS).

    Raises:
        ValueError: If access denied or deck_id is empty.
    """
    if not deck_id or not deck_id.strip():
        raise ValueError("deck_id cannot be empty")
    user_id = _get_user_id()
    decision = authorize(user_id=user_id, deck_id=deck_id, action=action, table=_storage.table)
    if not decision.allowed:
        logger.warning(
            "Access denied: user=%s deck=%s action=%s reason=%s",
            user_id, _log_safe(deck_id), action, _log_safe(decision.reason),
        )
        raise ValueError(f"Access denied: {decision.reason}")


# --- Role entry tools ---
#
# The payloads come from sdpm.entry (same code as the local server). What differs
# here is where things live: styles/templates are per user on S3, and a deck has
# to be materialised into a temporary directory before the core can read it.
# Hand-edit sync is CLI-only because it runs from a checkout.


_MATERIALIZE_FILES = {"deck.json", "deck.css", "specs/brief.md", "specs/outline.md", "specs/art-direction.html"}
_MATERIALIZE_SLIDE = re.compile(r"^slides/[A-Za-z0-9_-]+\.(?:json|html)$")


def _deck_format(deck_id: str) -> str:
    """deck.json outputFormat of an S3 deck; "pptx" when deck.json is unreadable or not an object.

    The fallback keeps the PPTX path unchanged; it is logged because an HTML deck
    whose deck.json cannot be read then fails with PPTX build errors. Raises
    ValueError for an explicit invalid outputFormat, which stops every build.
    """
    from sdpm.engine.schema import deck_output_format

    try:
        deck_json = _storage.get_deck_json(deck_id)
    except Exception as e:
        logger.warning("deck.json of %s unreadable, treating it as PPTX: %s", deck_id, e)
        return "pptx"
    if not isinstance(deck_json, dict):
        logger.warning("deck.json of %s is not an object, treating it as PPTX", deck_id)
    return deck_output_format(deck_json)


def _template_html(deck_id: str, deck_json: dict, root: Path) -> dict | None:
    """``sdpm.entry.template_html_view`` of an S3 deck's template, via the S3 conversion cache.

    None when deck.json names no template or anything fails (an aid, never a blocker).
    """
    if not deck_json.get("template"):
        return None
    from sdpm.entry import template_html_view
    from tools import template_html_cache
    from tools.generate import materialize_template

    try:
        dest = root / ".template"
        dest.mkdir(exist_ok=True)
        path = materialize_template(deck_id, _get_user_id(), deck_json, _storage, dest)
        template_html_cache.restore(path, _storage)
        view = template_html_view(path, cache_root=template_html_cache.resolve_root())
        template_html_cache.persist(path, _storage)
        return view
    except Exception:
        logger.warning("template_html failed for deck %s", deck_id, exc_info=True)
        return None


def _materialize_deck(deck_id: str, target: Path) -> None:
    """Download deck.json, deck.css, the three spec files and slides/*.json|html into ``target``.

    Strict allowlist on the relative key (no attachments, no path segments other
    than the ones named here), so a malformed key can never escape ``target``.
    """
    prefix = f"decks/{deck_id}/"
    for key in _storage.list_files(prefix=prefix, bucket=_storage.pptx_bucket):
        rel = key.removeprefix(prefix)
        if rel not in _MATERIALIZE_FILES and not _MATERIALIZE_SLIDE.match(rel):
            continue
        dest = target / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(_storage.download_file_from_pptx_bucket(key=key))


def _guide_collection(user_id: str) -> dict:
    """The user's guides over the ones bundled in the image, merged once per call.

    Third instance of the override pattern templates and styles already use: the engine
    reads the image, this adds the S3 side. Built here and passed in, so the listing, the
    hand-over and read_guides all resolve the same winning entry.
    """
    from sdpm.entry import bundled_guide_entries
    from sdpm.knowledge.reference import build_collection

    return build_collection([
        ("user", user_library.list_user_guides(_storage._s3, _storage.pptx_bucket, user_id)),
        ("builtin", bundled_guide_entries()),
    ])


@offloaded_tool
def start_presentation() -> str:
    """Start here for any slide work: a new deck, editing or importing a PPTX, restyling.
    Call it before any other sdpm tool; it returns the workflow to follow. To create or
    edit a reusable style, call start_style."""
    from sdpm.entry import start_presentation as _start

    user_id = _get_user_id()
    templates = template_mod.list_templates(storage=_storage, user_id=user_id).get("templates", [])
    payload = _start(templates=templates, output_dir="", collection=_guide_collection(user_id))
    return json.dumps(payload, ensure_ascii=False)


@offloaded_tool
def start_composing(
    deck_id: Annotated[str, Field(description="Deck ID from your instruction.")] = "",
    assigned_slugs: Annotated[
        list[str] | None,
        Field(description="Slides you own; other composers write the rest in parallel."),
    ] = None,
    mode: Annotated[Literal["pptx", "html"], Field(description='Mode from your instruction.')] = "pptx",
) -> str:
    """Call this first when your instruction gives you a deck_id and assigned_slugs: you
    are a composer. Returns the composer workflow, the deck's specs and your slides.
    specs_ok=false: stop and report the errors."""
    import tempfile

    from sdpm.engine.schema import read_deck_format
    from sdpm.entry import start_composing as _start

    if not deck_id or not deck_id.strip():
        return json.dumps(_start(mode=mode, collection=_guide_collection(_get_user_id())), ensure_ascii=False)
    _check_deck_access(deck_id, action="generate_pptx")
    collection = _guide_collection(_get_user_id())

    with tempfile.TemporaryDirectory() as tmpdir:
        root = Path(tmpdir)
        _materialize_deck(deck_id, root)
        if mode == "html":
            try:
                is_html = read_deck_format(root) == "html"
            except ValueError:  # the core reports an invalid outputFormat
                is_html = False
            deck_json = json.loads((root / "deck.json").read_text(encoding="utf-8")) if is_html else {}
            template_html = _template_html(deck_id, deck_json, root) if is_html else None
            payload = _start(
                root, assigned_slugs, deck_id=deck_id, template_html=template_html, mode="html",
                collection=collection,
            )
            return json.dumps(payload, ensure_ascii=False)
        analysis: dict | None = None
        try:
            template = json.loads((root / "deck.json").read_text(encoding="utf-8")).get("template") or ""
            if template:
                analysis = template_mod.analyze_template(
                    template_name=template, storage=_storage, user_id=_get_user_id()
                )
        except Exception:  # analysis is an aid, never a blocker
            analysis = None
        payload = _start(
            root, assigned_slugs, deck_id=deck_id, template_analysis=analysis or {}, collection=collection,
        )
    return json.dumps(payload, ensure_ascii=False)


@offloaded_tool
def start_style(
    base: Annotated[str, Field(description="Style to start from; a bundled one when empty.")] = "",
) -> str:
    """Call first to create or edit a reusable style. To restyle one deck, use
    start_presentation."""
    from sdpm.entry import start_style as _start

    user_id = _get_user_id()
    styles = reference.list_styles(storage=_storage, user_id=user_id).get("styles", [])
    base_html: str | None = None
    if base:
        if not user_library.is_valid_style_name(base):
            raise ValueError("Invalid style name")
        base_html = _style_html(user_id, base)  # None: sdpm.entry raises Style not found
    payload = _start(base, styles=styles, base_html=base_html, collection=_guide_collection(user_id))
    return json.dumps(payload, ensure_ascii=False)


# --- Workflow Tools ---


@offloaded_tool
def init_deck_workspace(
    name: Annotated[str, Field(description='Short deck name.')],
    output_format: Annotated[Literal["pptx", "html"], Field(description="html only when the user asks for an HTML deck.")] = "pptx",
) -> str:
    """Create an empty deck once the brief is agreed, before apply_style."""
    return json.dumps(
        init_mod.init_deck_workspace(
            name=name.strip(),
            user_id=_get_user_id(),
            storage=_storage,
            output_format=output_format,
            mcp_session_id=_request_mcp_session_id(),
            guide_collection=lambda: _guide_collection(_get_user_id()),
        ),
        ensure_ascii=False,
    )


@offloaded_tool
def check_specs(
    deck_id: Annotated[str, Field(description='Deck ID.')],
    assigned_slugs: Annotated[list[str] | None, Field(description='Slugs you will dispatch.')] = None,
) -> str:
    """Validate deck.json and specs/outline.md. Dispatch composers only when ok is true."""
    _check_deck_access(deck_id, action="generate_pptx")

    errors: list[str] = []
    try:
        deck_json = _storage.get_deck_json(deck_id)
    except Exception:
        errors.append("deck.json is missing")
        deck_json = {}

    outline_key = f"decks/{deck_id}/specs/outline.md"
    try:
        outline_text = _storage.download_file_from_pptx_bucket(key=outline_key).decode("utf-8")
    except Exception:
        errors.append("specs/outline.md is missing")
        outline_text = ""

    if errors:
        return json.dumps({"ok": False, "errors": errors, "warnings": [], "slugs": []})

    from sdpm.engine.schema import validate_specs

    return json.dumps(
        validate_specs(deck_json, outline_text, assigned_slugs),
        ensure_ascii=False,
    )


@offloaded_tool
def analyze_template(
    template: Annotated[str, Field(description='Template name, or attachments/imports/{importKey}/deck/template.pptx from import_attachment (needs deck_id).')],
    deck_id: Annotated[str, Field(description='Deck ID; needed for a deck template.')] = "",
) -> str:
    """Layouts with their placeholders, theme colors, fonts and slide size of a PPTX template."""
    if not template or not template.strip():
        return json.dumps({"error": "template is required"})

    # Analyze either a legacy deck-root template or a new immutable bundle template.
    if template == "template.pptx" or template.startswith("attachments/imports/"):
        if not deck_id:
            return json.dumps({"error": "deck_id is required for a deck-owned template"})
        if ".." in template.split("/") or (
            template != "template.pptx" and not template.endswith("/deck/template.pptx")
        ):
            return json.dumps({"error": "invalid deck template path"})
        try:
            import tempfile
            from pathlib import Path
            from sdpm.engine.analyzer import analyze_template as _analyze

            template_key = template
            data = _storage.download_file_from_pptx_bucket(f"decks/{deck_id}/{template_key}")
            # TemporaryDirectory (not mkdtemp): this server is long-running,
            # leaked tmpdirs would accumulate. The analysis dict holds no
            # file references, so cleanup on exit is safe.
            with tempfile.TemporaryDirectory() as tmpdir:
                tpl_path = Path(tmpdir) / "template.pptx"
                tpl_path.write_bytes(data)
                analysis = _analyze(tpl_path)
            analysis["templateName"] = template
            return json.dumps(analysis, ensure_ascii=False)
        except Exception as e:
            return json.dumps({"error": f"Failed to analyze deck-local template: {e}"})

    return json.dumps(
        template_mod.analyze_template(template_name=template, storage=_storage, user_id=_get_user_id()),
        ensure_ascii=False,
    )


# --- Attachment Tools ---


@offloaded_tool
def read_attachment(
    source: Annotated[str, Field(description='Upload handle from the [Attached:...] marker, or an https:// URL.')],
    offset: Annotated[int, Field(description='Byte offset to start from.')] = 0,
    limit: Annotated[int, Field(description='Max bytes, 512–10240.')] = 10240,
) -> dict[str, Any]:
    """Read a user's file or URL (PDF, Office, text, HTML, JSON) as paged, line-numbered
    text, or the image itself. Read-only; works before any deck exists. Paging:
    read_guides(["attachments"])."""
    from tools.attachment import read_attachment as _read

    return _read(
        source=source,
        user_id=_get_user_id(),
        storage=_storage,
        offset=offset,
        limit=limit,
    )


@offloaded_tool
def import_attachment(
    source: Annotated[str, Field(description='Upload handle from the [Attached:...] marker, or an https:// URL; or a deck ID to copy.')],
    deck_id: Annotated[str, Field(description='Deck ID.')],
    filename: Annotated[str, Field(description="File name; the source's name when empty.")] = "",
) -> str:
    """Copy a file or URL into the deck's attachments/ for slides to use: images become PNG,
    PDF/DOCX/XLSX give text and images, a PPTX gives its whole deck. Layout:
    read_guides(["attachments"]). A deck as the source is copied into this empty deck."""
    from tools.attachment import import_attachment as _import

    _check_deck_access(deck_id, action="edit_slide")
    return _import(
        source=source,
        deck_id=deck_id,
        user_id=_get_user_id(),
        storage=_storage,
        filename=filename,
        check_source_deck=lambda source_deck: _check_deck_access(source_deck, action="read"),
    )


# --- Generation Tools ---


@offloaded_tool
def generate_pptx(deck_id: Annotated[str, Field(description='Deck ID.')]) -> str:
    """Finalize a finished deck: full build, previews, knowledge-base sync and a whole-deck
    warnings report. run_python already rebuilds after each edit."""
    _check_deck_access(deck_id, action="generate_pptx")
    import traceback

    try:
        if _deck_format(deck_id) == "html":
            from tools.html_deck import finalize_html_deck

            result = finalize_html_deck(
                deck_id=deck_id, user_id=_get_user_id(), storage=_storage, kb_sync=_get_kb_sync(),
            )
            logger.info("generate_pptx (html) completed: deck=%s slides=%s", deck_id, result.get("slideCount"))
            return json.dumps(result, ensure_ascii=False)
        result = generate.generate_pptx(
            deck_id=deck_id, user_id=_get_user_id(), storage=_storage,
            kb_sync=_get_kb_sync(),
        )
        logger.info("generate_pptx completed: deck=%s slides=%s", deck_id, result.get("slideCount"))
        return json.dumps(result)
    except Exception as e:
        logger.exception("generate_pptx failed: deck=%s", deck_id)
        return json.dumps({"error": str(e), "traceback": traceback.format_exc()})


@offloaded_tool
def get_preview(
    deck_id: Annotated[str, Field(description='Deck ID.')],
    slugs: Annotated[list[str], Field(description='Slides to show; at least one.')],
    quality: Annotated[str, Field(description='low (800px, ~480 tokens/slide) for many slides; high (1280px, ~1229 tokens/slide) for detail.')] = "high",
) -> list:
    """PNG images of slides for visual review, once run_python or generate_pptx has built
    them."""
    _check_deck_access(deck_id, action="preview")
    if not slugs:
        return [{"type": "text", "text": "Error: slugs must not be empty"}]
    if quality not in ("low", "high"):
        quality = "high"
    try:
        deck_format = _deck_format(deck_id)
    except ValueError as e:
        return [{"type": "text", "text": f"Error: {e}"}]
    if deck_format == "html":
        return preview.get_html_preview(deck_id=deck_id, slugs=slugs, storage=_storage, quality=quality)
    _wait_for_pending_previews(deck_id)
    with _pending_lock:
        not_refreshed = dict(_unrefreshed_previews.get(deck_id, {}))
    try:
        return preview.get_preview(
            deck_id=deck_id,
            slugs=slugs,
            storage=_storage,
            quality=quality,
            not_refreshed=not_refreshed,
        )
    except _storage._s3.exceptions.NoSuchKey:
        return [{"type": "text", "text": f'Preview not available yet. Run generate_pptx(deck_id="{deck_id}") first.'}]
    except Exception as e:
        if "NoSuchKey" in str(e):
            return [
                {"type": "text", "text": f'Preview not available yet. Run generate_pptx(deck_id="{deck_id}") first.'}
            ]
        raise


# --- Asset Tools ---


@offloaded_tool
def search_assets(
    queries: contract.AssetQueries = [],
    limit: contract.AssetLimit = 20,
    source_filter: contract.AssetSourceFilter = [],
    kind_filter: contract.AssetKindFilter = [],
    theme_filter: contract.AssetThemeFilter = [],
    tag_filter: contract.AssetTagFilter = [],
) -> str:
    """Search icons, logos and images, bundled and the user's own. Each query word must match
    a key, alias or description from a word's start, even across words; a non-ASCII word may
    also match inside them or contain one of 2+ characters; case, width and kana are ignored.
    Order: all words whole in a key or alias; the rest; description only; ties: exact key or
    alias, shorter names. Filters apply together, to every query. Bundled ones are in English;
    the user's own may be named and tagged in the user's language. type is each source's own
    classification."""
    return json.dumps(
        assets.search_assets(
            queries=queries,
            storage=_storage,
            user_id=_get_user_id(),
            source_filter=source_filter,
            limit=limit,
            kind_filter=kind_filter,
            theme_filter=theme_filter,
            tag_filter=tag_filter,
        ),
        ensure_ascii=False,
    )


# --- Reference Tools ---


@offloaded_tool
def list_styles() -> str:
    """List design styles to choose one for apply_style."""
    user_id = _get_user_id()
    return json.dumps(reference.list_styles(storage=_storage, user_id=user_id), ensure_ascii=False)


@offloaded_tool
def apply_style(
    deck_id: Annotated[str, Field(description='Deck ID.')],
    style: Annotated[str, Field(description='Style name from list_styles.')],
    template: Annotated[str, Field(description='Template name.')] = "",
) -> str:
    """Apply a style, and optionally a template, to a deck: writes specs/art-direction.html
    and fills deck.json."""
    _check_deck_access(deck_id, action="edit_slide")
    if not user_library.is_valid_style_name(style):
        raise ValueError("Invalid style name")

    user_id = _get_user_id()
    style_text = _style_html(user_id, style)
    if style_text is None:
        raise FileNotFoundError(f"Style not found: {style}")
    html_bytes = style_text.encode("utf-8")

    from sdpm.api import (
        _changed_style_fields,
        merge_style_metadata,
        missing_deck_fields,
        style_field_sources,
        style_toc,
    )

    deck_data = _storage.get_deck_json(deck_id)
    completed = dict(deck_data)
    if template:
        completed["template"] = template

    template_analysis = None
    selected_template = completed.get("template")
    if selected_template:
        template_analysis = json.loads(analyze_template(template=selected_template, deck_id=deck_id))
        if template_analysis.get("error"):
            raise ValueError(template_analysis["error"])
    merged = merge_style_metadata(
        html_bytes.decode("utf-8"),
        template_analysis,
        completed,
    )
    sources = style_field_sources(merged)
    if template:
        sources["template"] = "argument"
    updated = _changed_style_fields(deck_data, merged)

    dest_key = f"decks/{deck_id}/specs/art-direction.html"
    _storage.upload_file(key=dest_key, data=html_bytes, content_type="text/html")
    if updated:
        _storage.put_deck_json(deck_id, merged)
    return json.dumps(
        {
            "applied": style,
            "files": {
                "specs/art-direction.html": {"path": "specs/art-direction.html", "bytes": len(html_bytes)},
                "deck.json": {"path": "deck.json", "content": merged},
            },
            "updated": updated,
            "sources": sources,
            "missing": missing_deck_fields(merged),
            "style_toc": style_toc(html_bytes.decode("utf-8")),
        }
    )


# --- Reference tools ---
# The guide tools take the caller's own collection (their S3 guides over the image's), so
# they are bound here rather than from the shared contract, which reads the filesystem.
# Same names, same parameters, same return shapes as the local surface.


@offloaded_tool
def list_guides(
    role: Annotated[str, Field(description='Role tag to filter by: orchestrator, composer, composer-pptx, composer-html, style, translate, management. Empty lists every guide.')] = "",
) -> str:
    """Which guides exist and what each one decides: yours first, then the bundled ones.

    Call it when you need a guide you were not given, or when asked about sdpm itself.
    Pass a name from here to read_guides.
    """
    from sdpm.knowledge.reference import guides_listing

    return json.dumps(guides_listing(_guide_collection(_get_user_id()), role), ensure_ascii=False)


@offloaded_tool
def read_guides(
    names: Annotated[list[str], Field(description='Guide names, as list_guides or your role document gave them.')],
) -> str:
    """Read guides by name, returned as one text with a heading per guide.

    The names come from your role document, which names what this role must read before
    its first step, or from list_guides.
    """
    from sdpm.knowledge.reference import guides_result

    return json.dumps(guides_result(_guide_collection(_get_user_id()), names), ensure_ascii=False)

# User-invoked entry points (slash commands / prompt menu): vibe, spec, style, translate
from sdpm.tools import prompts as _prompts  # noqa: E402

_prompts.register(mcp)


# --- MCP Apps: the style gallery on list_styles (user styles from S3, then the bundled ones),
# the deck viewer on check_specs and show_deck (S3 decks, after the caller's permission check) ---


def _read_style_htmls(names: list[str]) -> dict[str, str]:
    """name → HTML of the caller's own style, the organisation's or the bundled one of that name."""
    user_id = _get_user_id()
    found: dict[str, str] = {}
    for name in names:
        try:
            html = _style_html(user_id, name)
        except Exception:  # noqa: BLE001 - an unreadable organisation style is left out of the gallery
            logger.warning("style %s not read for the gallery", name, exc_info=True)
            continue
        if html is not None:
            found[name] = html
    return found


def _load_style_icons(ids) -> dict[str, bytes]:
    return user_library.load_catalog_icons(_storage._s3, _resource_bucket, ids)


from sdpm.tools import apps as _apps  # noqa: E402
from tools import deck_access as _deck_access  # noqa: E402

_apps.register(
    mcp, read_styles=_read_style_htmls, load_icons=_load_style_icons,
    deck=_deck_access.make(
        lambda: _storage, lambda deck_id, action: _check_deck_access(deck_id, action),
        # _check_deck_access's own decision for edit_slide, as a bool and without its log line.
        can_write=lambda deck_id: authorize(
            user_id=_get_user_id(), deck_id=deck_id, action="edit_slide", table=_storage.table,
        ).allowed,
        user_id=lambda: _get_user_id(),
    ),
    # What this server's list_styles and list_templates tools return: the caller's own lists.
    list_styles=lambda: reference.list_styles(storage=_storage, user_id=_get_user_id()),
    list_templates=lambda: template_mod.list_templates(storage=_storage, user_id=_get_user_id()),
)


# --- Utility Tools ---


@offloaded_tool
def list_templates() -> str:
    """List PPTX templates. start_presentation already returns this list."""
    return json.dumps(
        template_mod.list_templates(storage=_storage, user_id=_get_user_id()),
    )


@offloaded_tool
def code_to_slide(
    deck_id: Annotated[str, Field(description='Deck ID.')],
    code: Annotated[str, Field(description='Source code.')],
    name: Annotated[str, Field(description='File name without .json.')],
    language: Annotated[str, Field(description='Language for highlighting.')] = "python",
    theme: Annotated[str, Field(description='dark or light.')] = "dark",
    x: Annotated[int, Field(description='Left edge, px.')] = 0,
    y: Annotated[int, Field(description='Top edge, px.')] = 0,
    width: Annotated[int, Field(description='Width, px.')] = 800,
    height: Annotated[int, Field(description='Height, px.')] = 300,
) -> str:
    """Save code as a syntax-highlighted block in includes/<name>.json. Put it on a slide
    as {"type": "include", "src": "includes/<name>.json"}."""
    _check_deck_access(deck_id, action="edit_slide")
    result: dict = code_block_mod.code_block_to_include(
        deck_id=deck_id,
        code=code,
        name=name,
        storage=_storage,
        language=language,
        theme=theme,
        x=x,
        y=y,
        width=width,
        height=height,
    )
    # An include is a PPTX build input: the PPTX follows it as it follows a run_python write.
    from sdpm.api import pptx_refresh_plan

    changed = [result["include_path"]]
    try:
        is_pptx = _deck_format(deck_id) == "pptx"
    except ValueError as e:
        result.setdefault("errors", {})["outputFormat"] = str(e)
        is_pptx = False
    if is_pptx:
        _refresh_pptx_deck(deck_id, changed, None, pptx_refresh_plan(changed, None), result)
    return json.dumps(result, ensure_ascii=False)


# --- Code Execution (Code Interpreter) ---


@offloaded_tool
def run_python(
    purpose: Annotated[str, Field(description="One line on what this code does, in the user's language (shown in the UI).")],
    code: Annotated[str, Field(description='Python code.')],
    deck_id: Annotated[str, Field(description='Deck ID.')],
    measure_slides: Annotated[list[str] | None, Field(description='Slugs you edited: checks text overflow, lints and previews them.')] = None,
) -> str:
    """Run Python in the deck workspace: the way to read and write deck files. Helpers:
    read_json(path), write_json(path, data), read_text(path), write_text(path, text),
    list_files(subdir); open() works too. A write to a build input rebuilds the deck and
    previews the changed slides; the result says what was rebuilt."""
    if not deck_id:
        return json.dumps({
            "error": "deck_id is required: run_python runs inside a deck workspace "
                     "(create one with init_deck_workspace first)."
        })

    result: dict = {}

    # Writes persist by default. If the user only has read access, run the
    # sandbox without write-back instead of failing (read-only analysis).
    persist_writes = True
    try:
        _check_deck_access(deck_id, action="edit_slide")
    except ValueError:
        _check_deck_access(deck_id, action="read")
        persist_writes = False
        result["readOnly"] = "You have read-only access to this deck: file writes were not persisted."

    output, outline_warnings, lint_diagnostics, changed_paths, not_saved = sandbox_mod.execute_in_sandbox(
        code=code,
        storage=_storage,
        region=_region,
        deck_id=deck_id,
        persist_writes=persist_writes,
    )

    result["output"] = output
    if not_saved:
        result["notSaved"] = sandbox_mod.not_saved_notice(not_saved)
    if output == sandbox_mod.TIMED_OUT:
        # Nothing was saved, so measure_slides has nothing new to build.
        return json.dumps(result, ensure_ascii=False)

    if outline_warnings:
        result.setdefault("warnings", {})["outline"] = (
            "outline.md format violation. Read workflow `orchestrator` for the outline format."
        )

    if lint_diagnostics:
        errs = result.setdefault("errors", {})
        errs["lintDiagnostics"] = lint_diagnostics

    # HTML decks: rebuild output.html (+ thumbnails) on S3 instead of the PPTX
    # post-processing below. Read-only runs persist nothing, so they rebuild nothing.
    if changed_paths or measure_slides:
        try:
            deck_format = _deck_format(deck_id)
        except ValueError as e:
            # An explicit invalid outputFormat stops the build: no PPTX is produced.
            result.setdefault("errors", {})["outputFormat"] = str(e)
            return json.dumps(result, ensure_ascii=False)
    else:
        deck_format = None
    if deck_format == "html":
        from sdpm.engine.schema import is_html_build_input

        if persist_writes and (any(is_html_build_input(p) for p in changed_paths) or measure_slides):
            from tools.html_deck import refresh_html_deck

            refreshed = refresh_html_deck(
                deck_id, _get_user_id(), _storage, list(changed_paths),
                list(measure_slides) if measure_slides else None,
            )
            warnings = refreshed.pop("warnings", [])
            if warnings:
                existing = result.get("warnings")
                if isinstance(existing, dict):  # the outline lint's {"outline": …}
                    existing["html"] = warnings
                else:
                    result.setdefault("warnings", []).extend(warnings)
            result.update(refreshed)
        return json.dumps(result, ensure_ascii=False)

    # Post-processing: the PPTX artifact follows build-input changes; measure_slides
    # (and only measure_slides) triggers measurement; compose + preview images
    # follow the change (sdpm.api.refresh_pptx).
    from sdpm.api import pptx_refresh_plan

    plan = pptx_refresh_plan(changed_paths, measure_slides)
    if plan["build"]:
        _refresh_pptx_deck(deck_id, changed_paths, measure_slides, plan, result)
    return json.dumps(result, ensure_ascii=False)


def _refresh_pptx_deck(
    deck_id: str, changed_paths: list[str], measure_slides: list[str] | None, plan: dict[str, bool], result: dict
) -> None:
    """run_python post-processing of a PPTX deck: materialize the S3 workspace, run
    ``sdpm.api.refresh_pptx`` on it, refresh the PPTX artifact, and finish compose +
    WebP previews in the background. Merges into ``result``."""
    import shutil
    import traceback

    from sdpm.api import refresh_pptx
    from shared.artifact_keys import COMPOSE_DEFS, compose_prefix, latest_compose_keys
    from tools.generate import _prepare_workspace, build_scope, pin_workspace_build_config

    user_id = _get_user_id()
    phase: dict[str, float] = {}
    tmpdir: Path | None = None
    refresh = None
    in_background = False
    scope = contextlib.ExitStack()
    t = time.monotonic()
    try:
        # After this call's own writes, before the snapshot: a build with a higher rev
        # read them, so the highest epoch (previews, compose, defs) and the pptxRev
        # compare-and-swap both pick the newest slides/.
        epoch = _storage.next_build_rev(deck_id, user_id)
        tmpdir, slides, build_kwargs = _prepare_workspace(deck_id, user_id, _storage)
        # This call's own assets, for the build here and the background job it starts.
        scope.enter_context(build_scope(tmpdir))
        pin_workspace_build_config(tmpdir, build_kwargs)
        prefix = compose_prefix(deck_id)
        old_keys = _storage.list_files(prefix=prefix, bucket=_storage.pptx_bucket)
        latest = latest_compose_keys(old_keys, prefix)
        latest.pop(COMPOSE_DEFS, None)
        phase["prepare_s3"] = time.monotonic() - t

        t = time.monotonic()
        # Slides with no compose yet (first build, migration) are composed too.
        refresh = refresh_pptx(
            tmpdir, changed_paths, measure_slides,
            compose_also=[s["id"] for s in slides if s.get("id") and s["id"] not in latest],
        )
        phase["build"] = time.monotonic() - t
        refresh.merge_into(result)
        if "pptx_error" in refresh.result:
            result["pptx_error"] = f"PPTX build failed — the downloadable PPTX may be stale: {refresh.result['pptx_error']}"

        t = time.monotonic()
        if plan["artifact"] and refresh.pptx_path is not None:
            _refresh_pptx_artifact(deck_id, user_id, refresh.pptx_path, len(slides), result, refresh.notes_path,
                                   rev=epoch)
        phase["artifact_s3"] = time.monotonic() - t

        if refresh.render_slugs:
            # Everything the composer needs is in `result` now. The render (unless
            # measure_slides made it), compose (Web UI live preview) and the rendered
            # slugs' WebP take 5-10 s; they finish in the background, which owns
            # tmpdir from here on.
            if not refresh.render_error:  # a failed render makes no previews to wait for
                result["previewHint"] = (
                    f"Preview images are being generated for {', '.join(refresh.render_slugs)} "
                    f"(ready within seconds). Call get_preview(deck_id=\"{deck_id}\", slugs=[...]) to view."
                )
            pending = _register_pending_preview(deck_id)
            job = (deck_id, refresh, tmpdir, epoch, old_keys, latest, pending)
            try:
                _run_in_background(lambda: _finish_compose_and_previews(*job), name=f"compose-{deck_id}")
            except BaseException:
                _clear_pending_preview(deck_id, pending)  # the job never started: nothing to wait for
                raise
            in_background = True
    except Exception as e:
        msg = str(e)
        # "No slides found" is expected during early phases (outline/brief
        # editing before any slide JSON exists). Silently skip measure.
        if "No slides found" not in msg and "has no slides" not in msg:
            logger.exception("run_python post-processing failed: deck=%s", deck_id)
            if plan["verify"]:
                result["measure"] = json.dumps({"error": msg, "traceback": traceback.format_exc()})
            else:
                result["pptx_error"] = f"PPTX build failed — the downloadable PPTX may be stale: {msg}"
    finally:
        scope.close()
        if not in_background:
            if refresh is not None:
                refresh.close()
            if tmpdir is not None:
                shutil.rmtree(tmpdir, ignore_errors=True)
        if phase:
            logger.info(
                "run_python post-processing for deck %s: %s",
                deck_id, " ".join(f"{k}={v:.1f}s" for k, v in phase.items()),
            )


def _delete_quietly(key: str) -> None:
    try:
        _storage._s3.delete_object(Bucket=_storage.pptx_bucket, Key=key)
    except Exception:
        pass


def _refresh_pptx_artifact(deck_id: str, user_id: str, pptx_path: Path, slide_count: int, result: dict,
                           notes_path: Path | None = None, *, rev: int) -> None:
    """Upload the rebuilt PPTX and point the deck record at it (same shape as
    generate_pptx): with deck.json ``speakerNotes`` ``"markdown"`` the build wrote the
    speaker notes to ``notes_path``, uploaded beside the PPTX (same build id) as
    ``notesS3Key``; without it ``notesS3Key`` is cleared. The record moves only
    while ``rev`` is above its ``pptxRev``: a build of an older snapshot that finishes
    later deletes its own upload instead. A failure leaves the download artifact
    STALE, so it goes into ``result["pptx_error"]``, not only the log."""
    import uuid
    from datetime import datetime, timezone

    from shared.artifact_keys import no_notes_pptx_key
    from storage import StaleBuildError

    key = None
    notes_key = None
    recording = False
    try:
        build_id = uuid.uuid4()
        key = f"pptx/{deck_id}/{build_id}.pptx"
        _storage.upload_file(
            key=key,
            data=pptx_path.read_bytes(),
            content_type="application/vnd.openxmlformats-officedocument.presentationml.presentation",
        )
        if notes_path is not None:
            notes_key = f"pptx/{deck_id}/{build_id}.notes.md"
            _storage.upload_file(
                key=notes_key,
                data=notes_path.read_bytes(),
                content_type="text/markdown; charset=utf-8",
            )
        recording = True
        old = _storage.update_deck(
            deck_id=deck_id,
            user_id=user_id,
            updates={
                "pptxS3Key": key,
                "notesS3Key": notes_key,
                "updatedAt": datetime.now(timezone.utc).isoformat(),
                "slideCount": slide_count,
            },
            rev_attr="pptxRev",
            rev=rev,
        )
        # The record points at the new artifacts: delete the superseded ones so the
        # auto-refresh does not pile up orphans (best effort; lifecycle rules are the backstop).
        old_pptx = (old or {}).get("pptxS3Key")
        for old_key, new_key in (
            (old_pptx, key),
            ((old or {}).get("notesS3Key"), notes_key),
            (no_notes_pptx_key(old_pptx), no_notes_pptx_key(key)),
        ):
            if old_key and old_key != new_key:
                _delete_quietly(old_key)
    except StaleBuildError:
        # A build of a newer snapshot is already recorded: this one is not referenced.
        for orphan in (key, notes_key):
            if orphan:
                _delete_quietly(orphan)
    except Exception as e:
        logger.warning("PPTX artifact refresh failed: %s", e)
        result["pptx_error"] = (
            f"PPTX artifact refresh failed — the downloadable PPTX may be stale. Run generate_pptx to refresh it. ({e})"
        )
        # An upload failed: delete the orphans. A failed update_deck may still have been
        # applied (the response lost), so its uploads stay; lifecycle rules are the backstop.
        if not recording:
            for orphan in (key, notes_key):
                if orphan:
                    _delete_quietly(orphan)


def _finish_compose_and_previews(deck_id, refresh, tmpdir: Path, epoch: int, old_keys: list[str],
                                 latest: dict[str, str], pending: threading.Event) -> None:
    """Background part of run_python: the render (unless measure_slides made it in
    the call), WebP previews first (the composer's next get_preview waits on
    ``pending``), then the compose payloads for the Web UI, each slide's HTML blocks
    (``html/{deck}/block/``) before its payload."""
    import shutil
    from concurrent.futures import ThreadPoolExecutor

    from shared.artifact_keys import (
        COMPOSE_DEFS,
        HTML_CONTENT_TYPE,
        block_key,
        block_prefix,
        compose_key,
        compose_prefix,
        superseded_block_keys,
        superseded_compose_keys,
    )

    t0 = time.monotonic()
    try:
        uploaded: list[str] = []
        try:
            from PIL import Image

            shots = refresh.previews(scale_to=None, dpi=200)
            if shots.error:
                logger.warning("preview generation failed: %s", shots.error)
            for slug, png in shots.files.items():
                try:
                    webp = png.with_suffix(".webp")
                    Image.open(png).save(webp, "WEBP", quality=85)
                    _storage.upload_file(
                        key=f"previews/{deck_id}/{slug}_{epoch}.webp", data=webp.read_bytes(),
                        content_type="image/webp",
                    )
                    uploaded.append(slug)
                except Exception:
                    logger.warning("preview of %s failed for deck %s", slug, deck_id, exc_info=True)
            logger.info("previews uploaded for %s: %s", deck_id, ", ".join(uploaded))
        except Exception:
            logger.warning("preview generation failed", exc_info=True)
        _record_unrefreshed_previews(deck_id, set(refresh.render_slugs) - set(uploaded), epoch)
        _clear_pending_preview(deck_id, pending)

        try:
            prefix = compose_prefix(deck_id)

            def previous(slug: str) -> tuple[str, dict | None]:
                key = latest.get(slug)
                if not key:
                    return slug, None
                try:
                    return slug, json.loads(_storage.download_file_from_pptx_bucket(key))
                except Exception:
                    return slug, None

            # Each slug is independent (own S3 keys); the S3 round trips dominate.
            with ThreadPoolExecutor(max_workers=8) as pool:
                prev = {slug: data for slug, data in pool.map(previous, refresh.compose_slugs) if data is not None}
            composed = refresh.compose(prev)
            if composed.error:
                logger.error("compose failed: %s", composed.error)
            if composed.shortfall:
                logger.warning("compose for %s: %s", deck_id, composed.shortfall)
            if composed.defs is not None:
                _storage.upload_file(
                    key=compose_key(prefix, COMPOSE_DEFS, epoch),
                    data=json.dumps(composed.defs, ensure_ascii=False).encode(),
                    content_type="application/json",
                )
                # Older defs (only older than this snapshot) and legacy slide_{N}_*.json go.
                for k in superseded_compose_keys(old_keys, prefix, [COMPOSE_DEFS], epoch):
                    _delete_quietly(k)
                for k in old_keys:
                    if re.search(r"/slide_\d+_\d+\.json$", k):
                        _delete_quietly(k)

            blocks_at = block_prefix(deck_id)
            try:
                old_blocks = (_storage.list_files(prefix=blocks_at, bucket=_storage.pptx_bucket)
                              if composed.slides else [])
            except Exception:  # the old documents stay; the new ones are still written
                logger.warning("listing the HTML blocks of deck %s failed", deck_id, exc_info=True)
                old_blocks = []

            def upload(item: tuple[str, dict]) -> None:
                slug, payload = item
                try:
                    blocks = [(block_key(blocks_at, slug, epoch, i), html)
                              for i, html in enumerate(composed.blocks.get(slug, []))]
                except ValueError:  # a slug outside the artifact grammar keeps its posters
                    blocks = []
                for key, html in blocks:  # before the payload that points at them
                    _storage.upload_file(key=key, data=html.encode("utf-8"), content_type=HTML_CONTENT_TYPE)
                for k in superseded_block_keys(old_blocks, blocks_at, [slug], epoch):
                    _delete_quietly(k)
                _storage.upload_file(
                    key=compose_key(prefix, slug, epoch),
                    data=json.dumps(payload, ensure_ascii=False).encode(),
                    content_type="application/json",
                )
                for k in superseded_compose_keys(old_keys, prefix, [slug], epoch):  # this slug only
                    _delete_quietly(k)

            with ThreadPoolExecutor(max_workers=8) as pool:
                list(pool.map(upload, sorted(composed.slides.items())))
        except Exception:
            logger.error("compose failed", exc_info=True)
    finally:
        _clear_pending_preview(deck_id, pending)
        if refresh.render_error:
            logger.warning("run_python render failed for deck %s: %s", deck_id, refresh.render_error)
        refresh.close()
        shutil.rmtree(tmpdir, ignore_errors=True)
        logger.info("run_python background compose/previews for deck %s took %.1fs", deck_id, time.monotonic() - t0)


# --- Layout tools (bound from the shared contract) ---

offloaded_tool(contract.grid)
offloaded_tool(contract.arch_diagram)


# --- Style Execution (Code Interpreter) ---


@offloaded_tool
def run_style_python(
    purpose: Annotated[str, Field(description="One line on what this code does, in the user's language (shown in the UI).")],
    code: Annotated[str, Field(description='Python code; PIL, colorsys and numpy can be imported.')],
    style_name: Annotated[str | None, Field(description='Style to edit as style.html.')] = None,
    ref_styles: Annotated[list[str] | None, Field(description='Styles to read as ref/{name}.html.')] = None,
) -> str:
    """Run Python to write a style: style.html is style_name, and each run saves it to the
    user's styles; ref/ holds ref_styles, read-only."""
    if style_name and not user_library.is_valid_style_name(style_name):
        raise ValueError("Invalid style name: use letters, digits, '_' and '-'")
    user_id = _get_user_id()

    client = boto3.client("bedrock-agentcore", region_name=_region, config=SHORT_API)
    # User code may run for minutes and must not be retried — separate client.
    exec_client = boto3.client("bedrock-agentcore", region_name=_region, config=LONG_CALL)
    session = client.start_code_interpreter_session(
        codeInterpreterIdentifier="aws.codeinterpreter.v1",
        name=f"style-{user_id[:8]}",
        sessionTimeoutSeconds=300,
    )
    session_id = session["sessionId"]

    try:
        file_contents: list[dict[str, str]] = []

        # Load target style (baseline for change detection)
        baseline_style: str | None = None
        if style_name:
            html = _style_html(user_id, style_name)
            if html:
                baseline_style = html
                file_contents.append({"path": "style.html", "text": html})

        # Load reference styles
        if ref_styles:
            for ref_name in ref_styles:
                ref_html = _style_html(user_id, ref_name)
                if ref_html:
                    file_contents.append({"path": f"ref/{ref_name}.html", "text": ref_html})

        # Ensure directories exist
        setup_code = "import os\nos.makedirs('ref', exist_ok=True)\n"
        client.invoke_code_interpreter(
            codeInterpreterIdentifier="aws.codeinterpreter.v1",
            sessionId=session_id,
            name="executeCode",
            arguments={"language": "python", "code": setup_code},
        )

        # Write files into sandbox
        if file_contents:
            client.invoke_code_interpreter(
                codeInterpreterIdentifier="aws.codeinterpreter.v1",
                sessionId=session_id,
                name="writeFiles",
                arguments={"content": file_contents},
            )

        output = sandbox_mod.run_user_code(exec_client, session_id, code)
        if output is None:
            # The session is still busy with the code: skip the read-back.
            return json.dumps({"output": sandbox_mod.TIMED_OUT}, ensure_ascii=False)

        result: dict = {"output": output}

        # Persist style.html when it changed (always — no "unsaved" state)
        if style_name:
            read_code = "import sys\ntry:\n    print(open('style.html').read())\nexcept FileNotFoundError:\n    print('__NOT_FOUND__')\n"
            read_resp = client.invoke_code_interpreter(
                codeInterpreterIdentifier="aws.codeinterpreter.v1",
                sessionId=session_id,
                name="executeCode",
                arguments={"language": "python", "code": read_code},
            )
            style_html = sandbox_mod._collect_stream(read_resp)
            if (
                style_html
                and style_html.strip() != "__NOT_FOUND__"
                # print() appends a newline — compare newline-insensitively
                and style_html.rstrip("\n") != (baseline_style or "").rstrip("\n")
            ):
                try:
                    org_layer = _storage.org_layer(strict=True)
                    refusal = layers.name_refusal(
                        style_name, "styles", org_layer.styles if org_layer is not None else ())
                    if refusal is not None:
                        refusal += "; save under another name"
                except org_pack.OrgPackUnavailable:
                    refusal = f"{style_name} was not saved: the organisation pack could not be read; retry"
                if refusal is not None:
                    result["warning"] = refusal
                else:
                    key = user_library.user_style_key(user_id, style_name)
                    _storage.upload_file(key=key, data=style_html.encode("utf-8"), content_type="text/html")
                    result["saved"] = {"filename": f"{style_name}.html", "name": style_name}
        else:
            # No style_name → nothing can persist. If the code wrote
            # style.html anyway, that would be silent data loss — surface it.
            exists_resp = client.invoke_code_interpreter(
                codeInterpreterIdentifier="aws.codeinterpreter.v1",
                sessionId=session_id,
                name="executeCode",
                arguments={"language": "python", "code": "import os\nprint(os.path.exists('style.html'))\n"},
            )
            if sandbox_mod._collect_stream(exists_resp).strip() == "True":
                result["warning"] = (
                    "style.html was written but no style_name was given — "
                    "it was NOT persisted. Re-run with style_name=<name>."
                )

        return json.dumps(result, ensure_ascii=False)

    finally:
        sandbox_mod.stop_session(client, session_id)


def _style_html(user_id: str, name: str) -> str | None:
    """The HTML of the style ``name``: the user's own (S3), else the organisation's, else
    the bundled one in the image. None when the name is invalid or no layer has it."""
    from sdpm.knowledge.reference import BUNDLED_STYLES_DIR

    if not user_library.is_valid_style_name(name):
        return None
    try:
        return _storage.download_file_from_pptx_bucket(key=user_library.user_style_key(user_id, name)).decode("utf-8")
    except Exception:  # noqa: BLE001 - no user style of this name: try the organisation's
        pass
    html = org_pack.style_html(_storage.org_layer(), name)
    if html is not None:
        return html
    bundled = BUNDLED_STYLES_DIR / f"{name}.html"
    if bundled.is_file():
        return bundled.read_text(encoding="utf-8")
    return None


# --- Search + KB Sync (optional, requires KB) ---

_kb_sync = None
_kb_sync_resolved_at = 0.0
_KB_ID_TTL_S = 300

# The KB id is resolved on first use, not at import.
#
# Under AgentCore Runtime platformVersion V2 the process is snapshotted once its
# initialization completes, and every restored instance inherits that memory
# state. Anything read at import time is therefore frozen for the life of the
# snapshot — which is exactly wrong for an SSM parameter, since SSM exists so the
# value can change without a redeploy. Reading it at import pinned the runtime to
# a stale KB id until the next runtime update (on V1 the ~40-minute container
# recycling hid this by re-reading on its own).
#
# Registration of search_slides below is gated on configuration rather than on a
# successful read, so a transient SSM failure no longer removes the tool for the
# life of the process.
_kb_configured = bool((_kb_id or _kb_ssm_param) and _vector_bucket_name and _vector_index_name)


def _get_kb_sync():
    """Return a KBSync bound to the current KB id, or None if unavailable.

    Resolves the id from SSM on first use and refreshes it every
    ``_KB_ID_TTL_S`` seconds. Wall-clock time is used deliberately:
    ``time.monotonic()`` does not advance across a snapshot restore, so a
    duration measured against it can silently be wrong under V2.
    """
    global _kb_sync, _kb_sync_resolved_at
    if not _kb_configured:
        return None
    now = time.time()
    if _kb_sync is not None and (now - _kb_sync_resolved_at) < _KB_ID_TTL_S:
        return _kb_sync

    kb_id = _kb_id
    if not kb_id and _kb_ssm_param:
        try:
            kb_id = boto3.client("ssm", region_name=_region, config=SHORT_API).get_parameter(
                Name=_kb_ssm_param
            )["Parameter"]["Value"]
        except Exception as e:
            logger.warning("Could not resolve KB ID from SSM %s: %s", _kb_ssm_param, e)
            return _kb_sync  # keep serving the previous value if we had one
    if not kb_id:
        return None

    from tools.kb_sync import KBSync  # noqa: E402

    _kb_sync = KBSync(
        kb_id=kb_id,
        vector_bucket_name=_vector_bucket_name,
        vector_index_name=_vector_index_name,
        region=_region,
    )
    _kb_sync_resolved_at = now
    return _kb_sync


if _kb_configured:

    @offloaded_tool
    def search_slides(
        query: Annotated[str, Field(description="Natural-language query.")],
        scope: Annotated[str, Field(description="mine (your decks), public, or all.")] = "mine",
        deck_name: Annotated[str, Field(description="Partial match on deck name.")] = "",
        layout: Annotated[str, Field(description="Exact match on layout type.")] = "",
        days: Annotated[int, Field(description="Only slides from the last N days; 0 = all time.")] = 0,
    ) -> str:
        """Find existing slides by meaning across your (or public) decks — to reuse or
        reference earlier work.
        """
        kb = _get_kb_sync()
        if kb is None:
            return json.dumps({"error": "Knowledge base is not available"})
        user_id = _get_user_id()
        results = kb.search(
            query=query,
            user_id=user_id,
            scope=scope,
            deck_name=deck_name,
            layout=layout,
            days=days,
        )
        readable = readable_deck_ids(user_id, (r["deckId"] for r in results), _storage.table)
        results = [r for r in results if r["deckId"] in readable]
        return json.dumps({"results": results}, ensure_ascii=False)


# --- Startup preload (held in the platform V2 snapshot) ---
#
# What the first start_presentation and list_styles on a restored microVM would
# otherwise read from the lazily fetched root filesystem is read here, before the
# snapshot: the botocore service definitions of every AWS API this server calls, the
# bundled style listing and the role documents (dev, 2026-11-03: start_presentation on a
# new session 0.73 s -> 0.50 s). Only files baked into the image are read. No
# client is built, no credentials are resolved and no connection is opened: the
# default boto3 session only holds configuration and the parsed definitions until
# the first request builds a client (see AwsStorage).

_PRELOAD_SERVICES = (
    "s3", "dynamodb", "ssm", "bedrock-agentcore", "bedrock-runtime", "bedrock-agent-runtime", "s3vectors",
)
_PRELOAD_SERVICE_FILES = ("service-2", "endpoint-rule-set-1", "paginators-1", "waiters-2", "resources-1")
_PRELOAD_DATA_FILES = ("endpoints", "partitions", "sdk-default-configuration", "_retry")


def _preload() -> None:
    from botocore.exceptions import DataNotFoundError

    from sdpm import entry

    t0 = time.monotonic()
    try:
        # Every boto3.client() / boto3.resource() here goes through the default session,
        # so its loader is the one whose cache the definitions have to be in.
        if boto3.DEFAULT_SESSION is None:
            boto3.setup_default_session()
        loader = boto3.DEFAULT_SESSION._session.get_component("data_loader")
        for service in _PRELOAD_SERVICES:
            for type_name in _PRELOAD_SERVICE_FILES:
                try:
                    loader.load_service_model(service, type_name)
                except DataNotFoundError:  # not every service ships every file
                    pass
        for name in _PRELOAD_DATA_FILES:
            try:
                loader.load_data(name)
            except DataNotFoundError:
                pass
        reference.bundled_styles()
        entry.preload_references()
    except Exception:  # noqa: BLE001 - an optimisation only; the requests read the same files
        logger.warning("startup preload failed", exc_info=True)
    logger.info("startup preload took %.2fs", time.monotonic() - t0)


_preload()


if __name__ == "__main__":
    import uvicorn  # noqa: E402

    from shared import snapshot_random  # noqa: E402
    from sdpm.utils.image import confine_paths_to_base_dir  # noqa: E402

    # Deck builds run in a per-request working directory that holds only the deck's
    # own files (from S3) and the referenced assets: element paths stay inside it.
    # Set here, not at import, so tests that import this module keep Local rules.
    confine_paths_to_base_dir()

    # Before the server starts (and so before the V2 snapshot): OpenTelemetry ids and
    # retry jitter drawn from the random module stay distinct across restored microVMs.
    snapshot_random.install()

    app = mcp.streamable_http_app(**_HTTP_APP_OPTIONS)
    app.add_middleware(_CaptureHeadersMiddleware)
    uvicorn.run(app, host="0.0.0.0", port=8000)
