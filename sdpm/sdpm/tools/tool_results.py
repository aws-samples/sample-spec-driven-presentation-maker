# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""A tool's JSON result reaches the agent without indentation, on every server.

MCPServer writes the text content of a tool that returns a value other than a string as
``pydantic_core.to_json(value, fallback=str, indent=2)``. The indentation is only whitespace,
but the model reads all of it: in start_composing's result for a 22-slide HTML deck it was
about 6,000 of 30,700 characters (2026-12-06). ``install`` writes that text compact instead.

It rewrites a result only when its text is exactly the indented rendering of its
``structured_content``, so the JSON value the agent reads stays the same and
``structured_content`` is left as it is. Every other result passes through: a tool that
returns its own string (the remote server's tools return ``json.dumps``), an error, an
image, a result a tool built itself.
"""

from typing import Any

import pydantic_core
from mcp import types


def _compact(result: Any) -> Any:
    if not isinstance(result, types.CallToolResult) or result.is_error or result.structured_content is None:
        return result
    if len(result.content) != 1 or not isinstance(result.content[0], types.TextContent):
        return result
    block = result.content[0]
    structured = result.structured_content
    if block.text != pydantic_core.to_json(structured, fallback=str, indent=2).decode():
        return result
    text = pydantic_core.to_json(structured, fallback=str).decode()
    return result.model_copy(update={"content": [block.model_copy(update={"text": text})]})


def install(mcp: Any) -> None:
    """Make ``mcp`` (an ``MCPServer``) return its tools' JSON text content without indentation."""
    call_tool = mcp.call_tool

    async def compacted(name: str, arguments: dict[str, Any], context: Any = None) -> Any:
        return _compact(await call_tool(name, arguments, context))

    # MCPServer's tools/call handler calls self.call_tool, so the instance attribute wins.
    mcp.call_tool = compacted
