# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""SIGTERM guard: a stopped microVM ends its running turns and writes nothing more.

AgentCore sends SIGTERM to the process right after StopRuntimeSession (and when it
reclaims an idle microVM). uvicorn then waits for the running /invocations to finish,
with no time limit by default, and the platform kills the process only after a grace
period (about 10 s on V2, 28-60 s or more on V1). The turn and its composers keep
running and writing to S3, MCP and Memory meanwhile.

The guard, installed through the app's lifespan so it runs before uvicorn's own handler:
  1. closes the write gate (resilience.close_writes): tool calls, compose's direct MCP
     calls and Memory events (GatedMemorySessionManager) are dropped from then on;
  2. starts a watchdog that flushes OpenTelemetry and exits the process after
     EXIT_AFTER_S, whatever is still running (a composer thread blocked in a read);
  3. on a side thread (the handler may have interrupted a lock holder): sets every
     running turn's stop event, which Strands and the composers observe, and runs its
     stop callback (a work period's callback cancels its background tasks,
     session_runtime.py); then closes the sessions the process keeps (session_runtime.py,
     through add_close_hook) and the process's resident MCP clients (AWS Knowledge, and
     AWS Pricing's stdio subprocess), best effort: the watchdog's exit bounds it.
basic_agent passes GRACEFUL_SHUTDOWN_S to uvicorn so it stops waiting before that.
"""

import contextlib
import logging
import os
import signal
import sys
import threading
import time
from typing import Callable

from bedrock_agentcore.memory.integrations.strands.session_manager import AgentCoreMemorySessionManager
from strands.types.session import SessionMessage

import mcp_clients
from resilience import close_writes, writes_closed

logger = logging.getLogger("sdpm.agent")

GRACEFUL_SHUTDOWN_S = 2
EXIT_AFTER_S = 3.0

# Re-entrant: the SIGTERM handler takes it on the main thread, which may hold it already.
_lock = threading.RLock()
# Running turns: stop event -> what to call when the turn is stopped (or None).
_running: dict[threading.Event, Callable[[], object] | None] = {}
_exiting = threading.Event()
# Run on the close thread at SIGTERM, before the resident clients close (the session
# runtime closes its sessions' handles here).
_close_hooks: list[Callable[[], object]] = []


def add_close_hook(hook: Callable[[], object]) -> None:
    """Run ``hook`` on the SIGTERM close thread (best effort, bounded by the watchdog)."""
    with _lock:
        if hook not in _close_hooks:
            _close_hooks.append(hook)


def begin_turn(on_stop: Callable[[], object] | None = None) -> threading.Event:
    """Register a running turn and return its stop event (set on SIGTERM).

    ``on_stop`` runs when SIGTERM stops the turn (on the guard's side thread; keep it
    short, the watchdog's exit bounds it).
    Pair with end_turn() in a finally block.
    """
    stop = threading.Event()
    with _lock:
        _running[stop] = on_stop
    if writes_closed():
        stop.set()  # the process is already stopping
    return stop


def end_turn(stop: threading.Event) -> None:
    with _lock:
        _running.pop(stop, None)


def stop_all() -> int:
    """Close the write gate and set the stop event of every running turn."""
    close_writes()
    with _lock:
        running = list(_running.items())
    for stop, on_stop in running:
        stop.set()
        if on_stop is not None:
            try:
                on_stop()
            except Exception as e:  # noqa: BLE001 - the other turns still stop
                logger.warning("SIGTERM guard: a turn's stop callback failed: %s", e)
    return len(running)


class GatedMemorySessionManager(AgentCoreMemorySessionManager):
    """AgentCore Memory session manager that drops new events once the write gate is closed,
    and stores a merged message once."""

    def append_message(self, message, agent, **kwargs):
        """Replace the latest event when ``message`` is the latest message grown in place.

        Strands (1.63, ``Agent._append_continuation_messages``) merges continuation input
        whose role matches the last message into it (a background result delivered after
        the turn's final answer, or on a wake) and emits MessageAddedEvent again for the
        merged message, which keeps the tracking id. Appending it would store the
        assistant message twice, and a restored session would hold two consecutive
        assistant messages. (Upstream, that event would rather be MessageUpdatedEvent.)
        With the gate closed, the replacement's create_message returns None, so
        update_message deletes nothing.
        """
        latest = self._latest_agent_message.get(agent.agent_id)
        tracking_id = message.get("tracking_id")
        if (latest is not None and latest.message_id and tracking_id
                and latest.message.get("tracking_id") == tracking_id):
            self.update_message(self.session_id, agent.agent_id, SessionMessage.from_message(message, latest.message_id))
            return
        super().append_message(message, agent, **kwargs)

    def create_message(self, session_id, agent_id, session_message, **kwargs):
        if writes_closed():
            return None
        return super().create_message(session_id, agent_id, session_message, **kwargs)

    def create_agent(self, session_id, session_agent, **kwargs):
        if writes_closed():
            return None
        return super().create_agent(session_id, session_agent, **kwargs)


def _flush_telemetry() -> None:
    from opentelemetry import trace
    from opentelemetry._logs import get_logger_provider

    for provider in (trace.get_tracer_provider(), get_logger_provider()):
        flush = getattr(provider, "force_flush", None)
        if flush is not None:
            with contextlib.suppress(Exception):
                flush(1000)


def _exit_after(delay: float) -> None:
    time.sleep(delay)
    with _lock:
        running = len(_running)
    logger.warning("SIGTERM guard: exiting after %.1fs (%d turn(s) still registered)", delay, running)
    with contextlib.suppress(Exception):
        _flush_telemetry()
    for stream in (sys.stdout, sys.stderr):
        with contextlib.suppress(Exception):
            stream.flush()
    os._exit(0)


def _stop_and_close() -> None:
    stopped = stop_all()
    logger.warning("SIGTERM: stopped %d running turn(s); writes are closed", stopped)
    # After the turns: closing can block (a stdio subprocess that does not exit).
    _close_resident_clients()


def _close_resident_clients() -> None:
    with _lock:
        hooks = list(_close_hooks)
    for hook in hooks:
        try:
            hook()
        except Exception as e:  # noqa: BLE001 - best effort, the process is exiting anyway
            logger.warning("SIGTERM guard: a close hook failed: %s", e)
    try:
        mcp_clients.close_resident_clients()
    except Exception as e:  # noqa: BLE001 - best effort, the process is exiting anyway
        logger.warning("SIGTERM guard: closing the resident MCP clients failed: %s", e)


def _on_sigterm(previous):
    # The handler interrupts the main thread between two bytecodes, maybe inside a plain
    # lock it would need (a stop Event's, session_runtime's _loop_lock). So it only closes
    # the gate and starts threads; they stop the turns once the main thread lets go.
    def handler(signum, frame):
        close_writes()
        if not _exiting.is_set():  # signal handlers run on the main thread only: no race here
            _exiting.set()
            threading.Thread(target=_exit_after, args=(EXIT_AFTER_S,), daemon=True, name="stop-guard-exit").start()
            threading.Thread(target=_stop_and_close, daemon=True, name="stop-guard-close").start()
        if callable(previous):
            previous(signum, frame)  # uvicorn's handle_exit: begin the graceful shutdown
    return handler


def install() -> None:
    """Install the SIGTERM handler in front of the current one (uvicorn's)."""
    if threading.current_thread() is not threading.main_thread():
        return  # signal handlers can only be set from the main thread (as in uvicorn)
    signal.signal(signal.SIGTERM, _on_sigterm(signal.getsignal(signal.SIGTERM)))


@contextlib.asynccontextmanager
async def lifespan(app):
    """App lifespan: uvicorn has installed its signal handlers by the time this starts."""
    install()
    yield
