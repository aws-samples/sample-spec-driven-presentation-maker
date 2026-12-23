# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""SSE streaming: event transformation, keepalive, and cancellation management."""

import asyncio
import json
import logging
import threading
from typing import AsyncGenerator

from partial_json_parser import loads as _partial_loads
from strands import Agent

import background
from errors import CONTENT_FILTERED, error_event
from resilience import TURN_STOP_KEY

logger = logging.getLogger("sdpm.agent")

# Strands ends these turns normally (an AgentResult), with no text to show.
_FILTERED_STOPS = frozenset({"content_filtered", "guardrail_intervened"})

KEEPALIVE_INTERVAL = 5


def _task_id(ack: str) -> str:
    """The task id in a background dispatch notice (its ``Task ID: <id>`` line)."""
    for line in ack.splitlines():
        if line.startswith("Task ID: "):
            return line[len("Task ID: "):].strip()
    return ""


async def stream_agent(
    agent: Agent, user_query: str | list[dict] | None, session_id: str, cancel: asyncio.Event, cancel_signal: threading.Event,
    tool_stop: threading.Event | None = None,
    background_tools: frozenset[str] | None = None,
) -> AsyncGenerator:
    """Stream agent responses as SSE events with keepalive and safe cancellation.

    Args:
        agent: Initialized Strands Agent.
        user_query: The turn's input: text, content blocks (session_runtime.turn_input), or
            None to continue the history with no new input. Strands delivers settled
            background results before its model call either way.
        session_id: Session ID (for logging).
        cancel: Set when a newer HTTP prompt takes over this HTTP-started turn
            (session_runtime.py); the stream stops once the running tool has returned.
            Nothing else sets it: a stop sets ``cancel_signal``.
        cancel_signal: The turn's stop event, owned by the caller. Strands observes it
            (its ``cancel_signal``). Setting it ends the turn: Strands closes the running
            tool calls and stops.
        tool_stop: The stop event tools get through ``invocation_state`` (TURN_STOP_KEY);
            ``cancel_signal`` when None. The session runtime passes its work period's, so a
            background compose dispatched by this turn still sees a stop after it ended.
        background_tools: Tools that run as background tasks: their dispatch notice is
            yielded as ``{"taskStart": {toolUseId, name, taskId}}`` instead of a toolResult
            (an error result stays a toolResult). By default background.BACKGROUND_TOOLS
            when the Agent runs background tasks, else none.

    Yields:
        SSE event dicts.
    """
    if background_tools is None:
        background_tools = (frozenset(background.BACKGROUND_TOOLS)
                            if background.MANAGE_TOOL in agent.tool_names else frozenset())
    last_tool_use = None
    last_tool_use_id = ""
    last_yielded_input: dict = {}  # track fully-parsed input we've already sent
    tool_name_map: dict[str, str] = {}
    in_tool_execution = False

    def _tool_payload(tu: dict) -> dict:
        raw = tu.get("input", "")
        try:
            parsed = json.loads(raw) if isinstance(raw, str) and raw else raw
        except (ValueError, TypeError):
            parsed = {}
        return {"toolUse": {"name": tu.get("name", ""), "toolUseId": tu.get("toolUseId", ""), "input": parsed if isinstance(parsed, dict) else {}}}

    def _parse_input(tu: dict) -> dict | None:
        """Try to parse tool input JSON, including incomplete streaming JSON."""
        raw = tu.get("input", "")
        if isinstance(raw, dict):
            return raw if raw else None
        if not isinstance(raw, str) or not raw:
            return None
        try:
            parsed = _partial_loads(raw)
            return parsed if isinstance(parsed, dict) and parsed else None
        except Exception:
            return None

    def _should_stop() -> bool:
        return cancel.is_set() and not in_tool_execution

    async def _next(aiter):
        return await aiter.__anext__()

    stream_iter = agent.stream_async(
        user_query, cancel_signal=cancel_signal, invocation_state={TURN_STOP_KEY: tool_stop or cancel_signal},
    ).__aiter__()
    pending = None
    cancel_task: asyncio.Task | None = None
    finished = False

    try:
        while True:
            if pending is None:
                pending = asyncio.ensure_future(_next(stream_iter))
            # Wait on the cancel event too so cancellation wakes us immediately
            # instead of after the keepalive timeout. Once cancelled mid-tool we
            # stop watching it — _should_stop() re-checks when the tool result lands.
            wait_set = {pending}
            if not cancel.is_set():
                if cancel_task is None or cancel_task.done():
                    cancel_task = asyncio.ensure_future(cancel.wait())
                wait_set.add(cancel_task)
            done, _ = await asyncio.wait(wait_set, timeout=KEEPALIVE_INTERVAL, return_when=asyncio.FIRST_COMPLETED)
            if pending in done:
                try:
                    event = pending.result()
                    if isinstance(event, dict) and "event" in event:
                        yield event
                    elif isinstance(event, dict) and "current_tool_use" in event:
                        tu = event["current_tool_use"]
                        tu_id = tu.get("toolUseId", "")
                        if tu_id and tu_id != last_tool_use_id:
                            if last_tool_use:
                                yield _tool_payload(last_tool_use)
                            last_tool_use_id = tu_id
                            last_yielded_input = {}
                            tool_name_map[tu_id] = tu.get("name", "")
                            in_tool_execution = True
                            yield {"toolStart": {"name": tu.get("name", ""), "toolUseId": tu_id}}
                        last_tool_use = dict(tu)
                        # Early-emit full input as soon as JSON is parseable,
                        # so the UI can show instructions before the streaming tool finishes.
                        parsed = _parse_input(tu)
                        if parsed and parsed != last_yielded_input:
                            last_yielded_input = parsed
                            yield {"toolUse": {"name": tu.get("name", ""), "toolUseId": tu_id, "input": parsed}}
                    elif isinstance(event, dict) and "tool_stream_event" in event:
                        tse = event["tool_stream_event"]
                        data = tse.get("data")
                        tu = tse.get("tool_use", {})
                        if isinstance(data, dict):
                            yield {"toolStream": {"toolUseId": tu.get("toolUseId", last_tool_use_id), "name": tu.get("name", ""), "data": data}}
                    elif isinstance(event, dict) and "message" in event:
                        msg = event["message"]
                        if isinstance(msg, dict) and msg.get("role") == "user":
                            for block in msg.get("content", []):
                                if isinstance(block, dict) and "toolResult" in block:
                                    tr = block["toolResult"]
                                    tu_id = tr.get("toolUseId", "")
                                    content_text = ""
                                    for c in tr.get("content", []):
                                        if isinstance(c, dict) and "text" in c:
                                            content_text = c["text"]
                                            break
                                    in_tool_execution = False
                                    name = tool_name_map.get(tu_id, "")
                                    if name in background_tools and tr.get("status") != "error":
                                        yield {"taskStart": {"toolUseId": tu_id, "name": name, "taskId": _task_id(content_text)}}
                                        continue
                                    yield {"toolResult": {
                                        "toolUseId": tu_id,
                                        "name": name,
                                        "status": tr.get("status", "success"),
                                        "content": content_text,
                                    }}
                    elif isinstance(event, dict) and "result" in event:
                        stop = getattr(event["result"], "stop_reason", None)
                        if stop in _FILTERED_STOPS:
                            logger.warning("Model stopped the reply (%s) for session %s", stop, session_id[:12])
                            yield error_event(f"The model stopped its reply: {stop}", code=CONTENT_FILTERED)
                    pending = None

                    if _should_stop():
                        logger.info("Stopping stream for session %s", session_id[:12])
                        break

                except StopAsyncIteration:
                    finished = True
                    if last_tool_use:
                        yield _tool_payload(last_tool_use)
                    break
            else:
                if _should_stop():
                    logger.info("Stopping stream (idle) for session %s", session_id[:12])
                    break
                if not done:
                    yield {"keepalive": True}
    finally:
        if cancel_task is not None and not cancel_task.done():
            cancel_task.cancel()
        if not finished:
            # Left before Strands finished: an HTTP prompt took over, or the consumer of
            # this generator went away. Cancel through Strands and let the turn end itself,
            # so it stops with paired tool results instead of running on unobserved.
            logger.info("Cancelling agent turn for session %s", session_id[:12])
            cancel_signal.set()
            try:
                if pending is not None and not pending.done():
                    await pending
                async for _ in stream_iter:
                    pass
            except StopAsyncIteration:
                pass
            except Exception:
                logger.warning("Draining the cancelled turn failed for session %s", session_id[:12], exc_info=True)
