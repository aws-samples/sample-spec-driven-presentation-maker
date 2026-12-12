# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""A session's MCP clients read the latest JWT per request and restart an ended session.

agent/token_holder.py (TokenHolder, HolderAuth) and mcp_clients.ReconnectingMCPClient.
The MCP side runs in memory (MCPServer), so a restart is a real new MCP session.
"""

import asyncio
import base64
import json
import threading

import anyio
import httpx2
import pytest
from mcp.server.mcpserver import MCPServer

from agent_modules import load


def _jwt(sub: str, n: int = 0) -> str:
    body = base64.urlsafe_b64encode(json.dumps({"sub": sub, "n": n}).encode()).decode().rstrip("=")
    return f"h.{body}.s"


def _holder(sub="user-1", n=0):
    return load("token_holder").TokenHolder(sub, _jwt(sub, n))


def _client(holder, handler):
    return httpx2.Client(transport=httpx2.MockTransport(handler), auth=load("token_holder").HolderAuth(holder))


def test_each_request_carries_the_latest_token():
    holder = _holder()
    seen: list[str] = []

    def handler(request):
        seen.append(request.headers["Authorization"])
        return httpx2.Response(200)

    with _client(holder, handler) as client:
        client.get("https://mcp.test/")
        holder.set(_jwt("user-1", 1))
        client.get("https://mcp.test/")

    assert seen == [f"Bearer {_jwt('user-1', 0)}", f"Bearer {_jwt('user-1', 1)}"]
    assert holder.version == 2


def test_a_401_is_retried_once_with_a_newer_token():
    holder = _holder()
    seen: list[str] = []

    def handler(request):
        seen.append(request.headers["Authorization"])
        if len(seen) == 1:
            holder.set(_jwt("user-1", 1))  # a turn swapped the token while the request ran
            return httpx2.Response(401)
        return httpx2.Response(200)

    with _client(holder, handler) as client:
        assert client.get("https://mcp.test/").status_code == 200

    assert seen == [f"Bearer {_jwt('user-1', 0)}", f"Bearer {_jwt('user-1', 1)}"]
    assert holder.unauthorized_at is None


def test_a_401_without_a_newer_token_is_not_retried():
    holder = _holder()
    calls: list = []

    def handler(request):
        calls.append(request)
        return httpx2.Response(401)

    with _client(holder, handler) as client:
        assert client.get("https://mcp.test/").status_code == 401

    assert len(calls) == 1
    assert holder.unauthorized_at is not None
    holder.set(_jwt("user-1", 1))
    assert holder.unauthorized_at is None


@pytest.mark.parametrize("token", [_jwt("user-2"), "not-a-jwt", ""])
def test_a_token_of_another_user_is_refused(token):
    holder = _holder()

    with pytest.raises(PermissionError):
        holder.set(token)

    assert holder.token == _jwt("user-1") and holder.version == 1


def _jwt_exp(sub: str, exp, n: int = 0) -> str:
    body = base64.urlsafe_b64encode(json.dumps({"sub": sub, "n": n, "exp": exp}).encode()).decode().rstrip("=")
    return f"h.{body}.s"


def test_an_older_tabs_token_does_not_replace_a_newer_one():
    # Tab A opened with t1; tab B signed in later with t2. Each tab hands in its own token
    # with every steer. Step 1: B's steer; step 2: A's steer, after t1 expired.
    t1, t2 = _jwt_exp("user-1", 1000), _jwt_exp("user-1", 2000)
    holder = load("token_holder").TokenHolder("user-1", t1)
    steps = [threading.Event(), threading.Event()]
    done = [threading.Event(), threading.Event()]

    def tab(step: int, token: str):
        steps[step].wait(5)
        holder.set(token)
        done[step].set()

    threads = [threading.Thread(target=tab, args=(1, t2)), threading.Thread(target=tab, args=(0, t1))]
    for thread in threads:
        thread.start()
    steps[1].set()
    assert done[1].wait(5)
    assert holder.token == t2 and holder.version == 2
    steps[0].set()
    assert done[0].wait(5)
    for thread in threads:
        thread.join(5)

    assert holder.token == t2, "the older tab's token came back"
    assert holder.version == 2


def test_a_token_that_expires_later_replaces_the_held_one():
    holder = load("token_holder").TokenHolder("user-1", _jwt_exp("user-1", 1000))
    holder.unauthorized_at = 1.0

    holder.set(_jwt_exp("user-1", 1000, n=1))  # same exp: the held one stays
    assert holder.token == _jwt_exp("user-1", 1000) and holder.unauthorized_at == 1.0
    holder.set(_jwt_exp("user-1", 1000.5))

    assert holder.token == _jwt_exp("user-1", 1000.5) and holder.version == 2
    assert holder.unauthorized_at is None


@pytest.mark.parametrize("exp", [None, "3000", True, float("nan"), float("inf"), "missing"])
def test_a_token_without_a_readable_exp_does_not_replace_one_with_an_exp(exp):
    holder = load("token_holder").TokenHolder("user-1", _jwt_exp("user-1", 1000))
    holder.unauthorized_at = 1.0

    holder.set(_jwt("user-1", 1) if exp == "missing" else _jwt_exp("user-1", exp))

    assert holder.token == _jwt_exp("user-1", 1000) and holder.version == 1
    assert holder.unauthorized_at == 1.0
    holder.set(_jwt_exp("user-1", 2000))  # a refresh still lands
    assert holder.token == _jwt_exp("user-1", 2000) and holder.unauthorized_at is None


def test_a_holder_without_an_exp_takes_its_users_next_token():
    holder = _holder()

    holder.set(_jwt_exp("user-1", 1000))

    assert holder.token == _jwt_exp("user-1", 1000) and holder.version == 2


def test_a_holder_needs_its_owners_token():
    with pytest.raises(PermissionError):
        load("token_holder").TokenHolder("user-1", _jwt("user-2"))


# --- ReconnectingMCPClient ---------------------------------------------------


def _server(calls: list, entered: threading.Event | None = None) -> MCPServer:
    server = MCPServer("fake-presentation-maker")

    async def echo(text: str) -> str:
        calls.append(text)
        return text

    async def slow() -> str:
        calls.append("slow")
        if entered is not None:
            entered.set()
        await anyio.sleep(10)
        return "late"

    server.add_tool(echo, name="echo", description="echo")
    server.add_tool(slow, name="slow", description="slow")
    return server


def _reconnecting(server: MCPServer, transport=None):
    """A connected client held by the session handle, as session_handle.pm_client makes it."""
    from test_agent_tool_exposure import _in_memory_transport

    mcp_clients = load("mcp_clients")
    client = mcp_clients.ReconnectingMCPClient(transport or (lambda: _in_memory_transport(server)))
    asyncio.run(client.load_tools())
    client.add_consumer("session-handle")
    return client


def _end_session(client) -> None:
    """The MCP session ends (401, dropped connection); MCPClient forgets its consumers."""
    client.stop(None, None, None)
    assert not client.alive()


def test_an_ended_session_is_restarted_and_the_call_sent_once():
    calls: list = []
    client = _reconnecting(_server(calls))
    client.add_consumer("session-handle")
    try:
        client.stop(None, None, None)  # the session ended (401, dropped connection)
        client.add_consumer("session-handle")  # stop() forgets consumers; the handle's comes back
        assert not client.alive()

        result = client.call_tool_sync(tool_use_id="t1", name="echo", arguments={"text": "hi"})

        assert result["status"] == "success"
        assert calls == ["hi"]
        assert client.alive()
        assert "session-handle" in client._consumers
        assert [t.tool_name for t in asyncio.run(client.load_tools())] == ["echo", "slow"]
    finally:
        client.stop(None, None, None)


def test_an_ended_session_is_restarted_for_an_async_call():
    calls: list = []
    client = _reconnecting(_server(calls))
    try:
        client.stop(None, None, None)

        async def call():
            return await client.call_tool_async(tool_use_id="t1", name="echo", arguments={"text": "a"})

        assert asyncio.run(call())["status"] == "success"
        assert calls == ["a"]
    finally:
        client.stop(None, None, None)


def test_a_call_that_fails_in_flight_is_not_sent_again():
    calls: list = []
    entered = threading.Event()
    client = _reconnecting(_server(calls, entered))
    results: list = []
    worker = threading.Thread(
        target=lambda: results.append(client.call_tool_sync(tool_use_id="t1", name="slow", arguments={})),
    )
    try:
        worker.start()
        assert entered.wait(5)
        client.stop(None, None, None)  # the connection drops while the call runs
        worker.join(10)

        assert results and results[0]["status"] == "error"
        assert calls == ["slow"]
    finally:
        client.stop(None, None, None)


def test_a_restart_from_inside_a_running_loop_works():
    """compose_slides calls MCP synchronously from the agent's event loop."""
    calls: list = []
    client = _reconnecting(_server(calls))
    try:
        client.stop(None, None, None)

        async def inside_loop():
            return client.call_tool_sync(tool_use_id="t1", name="echo", arguments={"text": "x"})

        assert asyncio.run(inside_loop())["status"] == "success"
        assert calls == ["x"]
    finally:
        client.stop(None, None, None)


def test_a_failed_reconnect_keeps_the_consumers(monkeypatch):
    """SDPM-110: the handle's hold survives a restart whose reconnect fails."""
    mcp_clients = load("mcp_clients")
    client = _reconnecting(_server([]))
    try:
        _end_session(client)
        client.add_consumer("session-handle")  # the handle's hold, as before the session ended

        def unreachable(make):
            raise ConnectionError("runtime unreachable")

        monkeypatch.setattr(mcp_clients, "_run_blocking", unreachable)
        with pytest.raises(ConnectionError):
            client.restart()

        assert "session-handle" in client._consumers
    finally:
        client.stop(None, None, None)


def test_a_consumer_removed_during_a_restart_stays_removed(monkeypatch):
    """SDPM-045: the handle is closed while a call reconnects; the client then stops."""
    mcp_clients = load("mcp_clients")
    client = _reconnecting(_server([]))
    reconnecting, release = threading.Event(), threading.Event()
    real = mcp_clients._run_blocking

    def gated(make):
        reconnecting.set()
        assert release.wait(5)
        return real(make)

    monkeypatch.setattr(mcp_clients, "_run_blocking", gated)
    worker = threading.Thread(target=client.restart)
    try:
        _end_session(client)
        client.add_consumer("session-handle")
        worker.start()
        assert reconnecting.wait(5)

        client.remove_consumer("session-handle")  # SessionHandle.close() during the reconnect
        release.set()
        worker.join(10)

        assert not client._consumers
        assert not client.alive(), "a client nobody holds is stopped"
    finally:
        release.set()
        client.stop(None, None, None)


def _gated_transport(server: MCPServer, gate: threading.Event, entered: threading.Event):
    from contextlib import asynccontextmanager

    from test_agent_tool_exposure import _in_memory_transport

    @asynccontextmanager
    async def transport():
        entered.set()
        await anyio.to_thread.run_sync(lambda: gate.wait(5))
        async with _in_memory_transport(server) as streams:
            yield streams

    return transport()


def test_a_call_during_another_calls_restart_waits_for_it():
    """SDPM-055: while a restart connects, the session looks active; a call then is sent after it."""
    from test_agent_tool_exposure import _in_memory_transport

    calls: list = []
    server = _server(calls)
    gate, entered = threading.Event(), threading.Event()
    connects: list = []

    def transport():
        connects.append(1)
        return _in_memory_transport(server) if len(connects) == 1 else _gated_transport(server, gate, entered)

    client = _reconnecting(server, transport)
    results: dict = {}

    def call(name):
        results[name] = client.call_tool_sync(tool_use_id=name, name="echo", arguments={"text": name})

    first = threading.Thread(target=call, args=("a",))
    second = threading.Thread(target=call, args=("c",))
    try:
        _end_session(client)
        client.add_consumer("session-handle")
        first.start()
        assert entered.wait(5)  # a's restart is connecting

        second.start()
        second.join(0.5)
        gate.set()
        first.join(10)
        second.join(10)

        assert results["a"]["status"] == "success"
        assert results["c"]["status"] == "success", results["c"]
        assert sorted(calls) == ["a", "c"]
    finally:
        gate.set()
        client.stop(None, None, None)
