# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""A tool's JSON result reaches the agent without indentation (sdpm/sdpm/tools/tool_results.py).

MCPServer writes a dict result's text content with indent=2; the servers write it compact.
Only the whitespace changes: the JSON value and structured_content stay as they were.
"""

import asyncio
import json
from typing import Any

from mcp.client import Client
from mcp.server.mcpserver import MCPServer

from sdpm.tools import tool_results

PAYLOAD = {"static": {"workflow": "# Composer\n\nline"}, "deck": {"slugs": ["a", "b"], "ok": True}, "n": 1.5}


def _server(install: bool) -> MCPServer:
    server = MCPServer("results")

    def payload() -> dict[str, Any]:
        return PAYLOAD

    def own_text() -> str:
        return json.dumps(PAYLOAD, indent=2)

    def refuses() -> dict[str, Any]:
        raise ValueError("no")

    for fn in (payload, own_text, refuses):
        server.add_tool(fn)
    if install:
        tool_results.install(server)
    return server


def _call(server: MCPServer, name: str):
    async def run():
        async with Client(server, mode="legacy") as client:
            return await client.call_tool(name, {})

    return asyncio.run(run())


def test_a_dict_result_is_written_compact_with_the_same_value():
    before = _call(_server(False), "payload")
    after = _call(_server(True), "payload")
    assert "\n  " in before.content[0].text
    assert after.content[0].text == '{"static":{"workflow":"# Composer\\n\\nline"},"deck":{"slugs":["a","b"],"ok":true},"n":1.5}'
    assert json.loads(after.content[0].text) == json.loads(before.content[0].text) == PAYLOAD
    assert after.structured_content == before.structured_content == PAYLOAD


def test_a_tool_that_returns_its_own_text_and_an_error_pass_through():
    server = _server(True)
    own = _call(server, "own_text")
    assert own.content[0].text == json.dumps(PAYLOAD, indent=2)
    assert own.structured_content == {"result": json.dumps(PAYLOAD, indent=2)}
    refused = _call(server, "refuses")
    assert refused.is_error and refused.content == _call(_server(False), "refuses").content
