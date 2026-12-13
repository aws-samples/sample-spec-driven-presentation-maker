# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""ACP-specific MCP server entry point.

Independent mcp instance with ACP-tailored tools:
- Common tools registered from tools.py (1-line each)
- Sandbox tools: run_python, run_style_python (shared via sandbox_tools.py)
- ACP-specific tools: hearing, read_attachment, import_attachment

Usage:
    uv run python server_acp.py
    # or in .kiro/agents/*.json: {"command": "uv", "args": ["run", "python", "server_acp.py"]}
"""

import sys
from pathlib import Path
from typing import Annotated

from pydantic import Field

# Prefer checkout sources only when this file is running from the repository.
# Installed wheels resolve sdpm and shared from their normal site-packages paths.
_HERE = Path(__file__).resolve().parent
_REPO_ROOT = _HERE.parents[1]
_SKILL_DIR = _REPO_ROOT / "sdpm"
if (_SKILL_DIR / "sdpm" / "config.py").is_file():
    sys.path.insert(0, str(_SKILL_DIR))
    sys.path.insert(0, str(_REPO_ROOT))

import os  # noqa: E402
import sandbox_tools  # noqa: E402
import compose_dispatch  # noqa: E402
from sdpm import tools  # noqa: E402
from sdpm.tools import tool_errors  # noqa: E402
from sdpm.tools import tool_results  # noqa: E402
from sdpm.api import _get_output_base_dir  # noqa: E402
from sdpm.tools.attachment.contracts import (  # noqa: E402
    import_attachment as _import_attachment,
    read_attachment as _read_attachment,
)
from sdpm.tools.attachment.source import classify_source, validate_local_source  # noqa: E402
from mcp.server.mcpserver import MCPServer  # noqa: E402


# Same deck root as the CLI, server.py and the Local Web UI (order in _get_output_base_dir).
_DECK_ROOT = _get_output_base_dir().resolve()
_RAW_ATTACHMENT_ROOT = _DECK_ROOT / ".attachments"


def read_attachment(
    source: Annotated[str, Field(description="Absolute path under the attachment home, or https:// URL.")],
    offset: Annotated[int, Field(description="Byte offset to start from.")] = 0,
    limit: Annotated[int, Field(description="Max bytes, 512–10240.")] = 10240,
) -> dict:
    """Read a user's file or URL (PDF, Office, text, HTML, JSON) as paged, line-numbered
    text, or an image's metadata. Read-only; works before any deck exists. Paging:
    read_guides(["attachments"])."""
    if classify_source(source) == "local_path":
        try:
            validate_local_source(source, allow_any_path=False, root=_RAW_ATTACHMENT_ROOT)
        except Exception as error:
            return {"error": {"code": getattr(error, "code", "VALIDATION_ERROR"), "message": str(error)}}
    return _read_attachment(source=source, offset=offset, limit=limit)


def import_attachment(
    source: Annotated[str, Field(description="Absolute path under the attachment home, or https:// URL; or a deck directory to copy.")],
    deck_id: Annotated[str, Field(description="Deck directory path.")],
    filename: Annotated[str, Field(description="File name; the source's name when empty.")] = "",
) -> dict:
    """Copy a file or URL into the deck's attachments/ for slides to use: images become PNG,
    PDF/DOCX/XLSX give text and images, a PPTX gives its whole deck. Layout:
    read_guides(["attachments"]). A deck as the source is copied into this empty deck."""
    try:
        deck_path = Path(deck_id).resolve(strict=True)
        deck_path.relative_to(_DECK_ROOT)
        if classify_source(source) == "local_path":
            if Path(source).is_absolute() and Path(source).is_dir():
                # A deck source: one of the decks this server serves, like deck_id. The
                # checked path is the one copied.
                source = str(Path(source).resolve(strict=True))
                Path(source).relative_to(_DECK_ROOT)
            else:
                validate_local_source(source, allow_any_path=False, root=_RAW_ATTACHMENT_ROOT)
    except Exception as error:
        return {"error": {"code": getattr(error, "code", "VALIDATION_ERROR"), "message": str(error)}}
    return _import_attachment(source=source, deck_id=str(deck_path), filename=filename)

# ---------------------------------------------------------------------------
# MCP Server (independent instance — no instructions for ACP agents)
# ---------------------------------------------------------------------------

mcp = MCPServer("sdpm-acp")
tool_errors.install(mcp)
tool_results.install(mcp)

# ---------------------------------------------------------------------------
# Common tools (1-line registration)
# ---------------------------------------------------------------------------

mcp.tool()(tools.start_presentation)
mcp.tool()(tools.start_composing)
mcp.tool()(tools.start_style)
mcp.tool()(tools.init_deck_workspace)
mcp.tool()(tools.check_specs)
mcp.tool()(tools.analyze_template)
mcp.tool()(tools.generate_pptx)
mcp.tool()(tools.search_assets)
mcp.tool()(tools.list_templates)
mcp.tool()(tools.list_styles)
mcp.tool()(tools.apply_style)
mcp.tool()(tools.list_guides)
mcp.tool()(tools.read_guides)
mcp.tool()(sandbox_tools.code_to_slide)  # the contract tool, rebuilt after its write
mcp.tool()(tools.grid)
mcp.tool()(tools.arch_diagram)

# User-invoked entry points (slash commands / prompt menu): vibe, spec, style, translate
from sdpm.tools import prompts as _prompts  # noqa: E402

_prompts.register(mcp)

# Attachment tools (stateless pipeline)
mcp.tool()(read_attachment)
mcp.tool()(import_attachment)

# Sandbox tools (shared)
mcp.tool()(sandbox_tools.run_python)
mcp.tool()(sandbox_tools.run_style_python)

# Web UI compose tools: only for the kiro-cli the Local Web UI starts with SDPM_LOCAL_COMPOSE=1
# (it runs the composers itself). Any other value, or none, registers nothing.
if os.environ.get("SDPM_LOCAL_COMPOSE") == "1":
    mcp.tool()(compose_dispatch.compose_slides)
    mcp.tool()(compose_dispatch.message_composer)

# ---------------------------------------------------------------------------
# ACP-only tools
# ---------------------------------------------------------------------------


_Q_DESC = (
    '{"header": chip label, ~6 CJK / ~12 Latin chars, "type": "single_select" | "multi_select" '
    '| "free_text", "text": str, "options": 2-4 for select types, each {"label": short, '
    '"description": one line on what it leads to, "recommended"?: bool}, "placeholder"?: str}.'
)
_Q = Annotated[dict | None, Field(description="Next question, same shape as q0.")]


@mcp.tool()
def hearing(
    q0: Annotated[dict, Field(description=_Q_DESC)],
    q1: _Q = None,
    q2: _Q = None,
    q3: _Q = None,
) -> str:
    """Ask the user up to four questions on one card; the answers arrive in their next
    message. Make your hypothesis the recommended option and say why in its description.
    The card adds "Other" itself. For more, ask on another card after the reply."""
    return "Questions displayed to user. Wait for their response."


def main() -> None:
    """Run the ACP-specific MCP server over stdio."""
    # Same as server.py: fetch the icon catalogs in the background when none is installed,
    # so a Web UI user never has to run an install command. SDPM_AUTO_INSTALL_ASSETS=0 opts out.
    if os.environ.get("SDPM_AUTO_INSTALL_ASSETS", "1") != "0":
        from sdpm.knowledge.assets.download import ensure_assets_installed_async

        ensure_assets_installed_async()
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
