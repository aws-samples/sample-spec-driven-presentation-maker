# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""The real compose_slides as a background task of an orchestrator Agent
(agent/modes/composer.py, agent/background.py).

The orchestrator and the composers are real Strands Agents on scripted models; the
Presentation Maker clients are agent_stop_fakes.FakeMCP, which records every composer
write with a timestamp.
"""

import asyncio
import json
import threading
import time

import pytest
from strands import Agent

from agent_modules import load
from agent_stop_fakes import GROUPS, FakeMCP, Recorder, ScriptedModel
from test_agent_background import PolicyModel, _until, result_text, tool_results


def _composer_writes(recorder) -> list[dict]:
    return [r for r in recorder.read() if r["kind"] == "tool" and r["who"] == "composer"]


def _orchestrator_policy(messages, groups=GROUPS):
    last = messages[-1]
    if last["role"] == "user" and any("Make" in b.get("text", "") for b in last["content"]):
        return ("tool", "compose_slides", {"deck_id": "deck1", "slide_groups": groups})
    results = tool_results(last)
    if results and "Background task dispatched" in result_text(results[0]):
        return ("text", "Composers started.")
    return ("text", "Report seen.")


def _finishing_composer(messages):
    """Writes one slide, then answers."""
    results = tool_results(messages[-1])
    if results and "wrote" in result_text(results[0]):
        return ("text", "Done.")
    return ("tool", "write_slide", {"slug": "x"})


@pytest.fixture
def env(monkeypatch, tmp_path):
    resilience = load("resilience")
    monkeypatch.setattr(resilience, "_writes_closed", threading.Event())
    monkeypatch.setenv("COMPOSER_MAX_TOOL_CALLS", "30")  # a composer that misses the stop ends anyway
    import composition

    composition.clear_process_cache()
    recorder = Recorder(tmp_path / "calls.jsonl")

    def build(composer_model, groups=GROUPS, parent=None):
        background = load("background")
        compose_slides = load("modes.composer").make_compose_slides(
            [parent or FakeMCP(recorder, "parent")], composer_model,
            composer_mcp_factory=lambda _sid: FakeMCP(recorder, "composer", tool_seconds=0.3),
        )
        orchestrator_model = PolicyModel(lambda messages: _orchestrator_policy(messages, groups))
        agent = Agent(model=orchestrator_model, tools=[compose_slides], callback_handler=None,
                      background_tasks=background.CONFIG)
        background.hide_manage_tool(agent)
        background.deliver_as_text(agent)
        return agent, orchestrator_model

    try:
        yield recorder, build, resilience.TURN_STOP_KEY, load("background")
    finally:
        composition.clear_process_cache()


def test_the_dispatch_returns_while_composers_run_and_the_report_arrives_on_the_next_invocation(env):
    recorder, build, stop_key, background = env
    stop = threading.Event()

    async def run():
        agent, model = build(PolicyModel(_finishing_composer))
        started = time.monotonic()
        await agent.invoke_async("Make the deck.", invocation_state={stop_key: stop})
        returned = time.monotonic() - started
        running = len(background.pending(agent))
        await _until(lambda: background.undelivered(agent), timeout=10)
        await agent.invoke_async(None, invocation_state={stop_key: stop})
        return agent, model, returned, running

    agent, model, returned, running = asyncio.run(run())

    assert running == 1 and returned < 1.0
    assert not stop.is_set(), "a completed compose leaves the period's stop unset (no GeneratorExit)"
    assert agent.messages[-1]["content"] == [{"text": "Report seen."}]
    (delivered,) = background.delivered(model.calls[-1]["messages"][-1])
    report = json.loads(background.result_text(delivered))
    assert report["status"] == "completed" and sorted(report["generated_slides"]) == ["a", "b"]
    assert any(r["name"] == "generate_pptx" for r in recorder.read() if r["kind"] == "mcp")


@pytest.mark.parametrize(
    "groups,error",
    [
        ([{"slugs": ["a", "b"], "instruction": "Compose."}, {"slugs": ["b"], "instruction": "Compose."}],
         "slug 'b' is in groups 1 and 2"),
        ([{"slugs": ["a", "a"], "instruction": "Compose."}], "slug 'a' is listed twice in group 1"),
    ],
    ids=["across-groups", "in-one-group"],
)
def test_a_slug_listed_twice_is_refused_before_any_composer_runs(env, groups, error):
    recorder, build, stop_key, background = env
    stop = threading.Event()

    async def run():
        agent, _ = build(PolicyModel(_finishing_composer), groups)
        await agent.invoke_async("Make the deck.", invocation_state={stop_key: stop})
        await _until(lambda: not background.pending(agent), timeout=10)
        if background.undelivered(agent):  # else the report already reached the first invocation
            await agent.invoke_async(None, invocation_state={stop_key: stop})
        return agent

    agent = asyncio.run(run())

    (delivered,) = [task for message in agent.messages for task in background.delivered(message)]
    report = json.loads(background.result_text(delivered))
    assert report["status"] == "error" and report["errors"] == [error]
    assert _composer_writes(recorder) == []
    assert [r for r in recorder.read() if r["kind"] == "mcp"] == []


def test_cancel_all_sets_the_stop_and_the_composers_stop_without_blocking_the_loop(env):
    recorder, build, stop_key, background = env
    stop = threading.Event()

    async def run():
        agent, _ = build(ScriptedModel(recorder))  # composers write until stopped
        ticks: list[float] = []

        async def ticker():
            while True:
                ticks.append(time.monotonic())
                await asyncio.sleep(0.05)

        ticking = asyncio.create_task(ticker())
        await agent.invoke_async("Make the deck.", invocation_state={stop_key: stop})
        await _until(lambda: len(_composer_writes(recorder)) >= 2, timeout=10)
        cancelled_at = time.time()
        await background.cancel_all(agent)
        await _until(lambda: not background.pending(agent), timeout=2)
        await asyncio.sleep(1.5)  # the composers' running writes end; nothing new starts
        ticking.cancel()
        gaps = [b - a for a, b in zip(ticks, ticks[1:])]
        return agent, cancelled_at, max(gaps)

    agent, cancelled_at, worst_gap = asyncio.run(run())

    assert stop.is_set(), "compose_slides set the stop on its cancellation"
    assert worst_gap < 0.5
    assert [t["status"] for t in background.undelivered(agent)] == ["cancelled"]
    assert [r for r in _composer_writes(recorder) if r["t"] > cancelled_at + 1.0] == []


class _BlockingCalls(FakeMCP):
    """The parent client: its call_tool_sync blocks while the call's toolUseId starts with
    ``prefix`` (precheck- check_specs, resolve- resolve_parts, build- generate_pptx), until
    released."""

    def __init__(self, recorder, prefix: str):
        super().__init__(recorder, "parent")
        self.prefix = prefix
        self.entered = threading.Event()
        self.release = threading.Event()

    def call_tool_sync(self, tool_use_id, name, arguments, **kwargs):
        if tool_use_id.startswith(self.prefix):
            self.entered.set()
            self.release.wait(10)
        return super().call_tool_sync(tool_use_id, name, arguments, **kwargs)


@pytest.mark.parametrize("prefix", ["precheck-", "resolve-", "build-"])
def test_cancel_all_does_not_wait_for_compose_s_own_mcp_call(env, prefix):
    """check_specs, resolve_parts and generate_pptx run off the event loop (Strands runs the
    task on the caller's loop): the turn returns, the loop keeps running while one is in
    flight, and a stop then ends the task at once."""
    recorder, build, stop_key, background = env
    stop = threading.Event()
    parent = _BlockingCalls(recorder, prefix)

    async def run():
        agent, _ = build(PolicyModel(_finishing_composer), parent=parent)
        ticks: list[float] = []

        async def ticker():
            while True:
                ticks.append(time.monotonic())
                await asyncio.sleep(0.05)

        ticking = asyncio.create_task(ticker())
        try:
            await agent.invoke_async("Make the deck.", invocation_state={stop_key: stop})
            await _until(parent.entered.is_set, timeout=10)
            started = time.monotonic()
            await background.cancel_all(agent)
            await _until(lambda: not background.pending(agent), timeout=5)
            took = time.monotonic() - started
            await asyncio.sleep(0.3)
        finally:
            ticking.cancel()
            parent.release.set()
        gaps = [b - a for a, b in zip(ticks, ticks[1:])]
        return agent, took, max(gaps)

    agent, took, worst_gap = asyncio.run(run())

    assert took < 1.0, f"cancel_all waited {took:.1f}s for the {prefix} call"
    assert worst_gap < 0.5
    assert stop.is_set()
    assert [t["status"] for t in background.undelivered(agent)] == ["cancelled"]


class _FailOnce(FakeMCP):
    """The parent client: the first call whose toolUseId starts with ``prefix`` fails with a
    transport error, so call_tool_with_retry backs off before its next attempt."""

    def __init__(self, recorder, prefix: str):
        super().__init__(recorder, "parent")
        self.prefix = prefix
        self.calls: list[str] = []
        self.failed = threading.Event()

    def call_tool_sync(self, tool_use_id, name, arguments, **kwargs):
        if tool_use_id.startswith(self.prefix):
            self.calls.append(name)
            if not self.failed.is_set():
                self.failed.set()
                raise ConnectionError("transport dropped")
        return super().call_tool_sync(tool_use_id, name, arguments, **kwargs)


@pytest.mark.parametrize("prefix,name", [("precheck-", "check_specs"), ("build-", "generate_pptx")])
def test_a_stop_in_the_retry_backoff_ends_the_compose_as_cancelled(env, prefix, name):
    """The session sets the stop before cancel_all runs (call_soon_threadsafe): a Stop in
    a retry's backoff can end the call on its worker thread first. The compose then
    reports cancelled, not a failed task (check_specs) or a completed deck with a
    build_error (generate_pptx), and no retry is made."""
    recorder, build, stop_key, background = env
    stop = threading.Event()
    parent = _FailOnce(recorder, prefix)

    async def run():
        agent, _ = build(PolicyModel(_finishing_composer), parent=parent)
        await agent.invoke_async("Make the deck.", invocation_state={stop_key: stop})
        await _until(parent.failed.is_set, timeout=10)
        stop.set()  # the Stop alone: cancel_all has not run yet
        await _until(lambda: background.undelivered(agent), timeout=2)
        return agent

    agent = asyncio.run(run())

    (task,) = background.undelivered(agent)
    assert task["status"] == "completed", background.result_text(task)
    report = json.loads(background.result_text(task))
    assert report["status"] == "cancelled" and "build_error" not in report
    assert report["notice"].startswith("Stopped: the turn was cancelled")
    assert parent.calls == [name]


def test_a_cancelled_compose_reaches_the_model_as_an_empty_cancelled_result(env):
    """Pins today's delivery after the stop button: cancel_all marks the task cancelled at
    once and Strands drops what compose returns later, so the model gets the status with no
    report; it reads the deck itself when it needs to know what the deck holds."""
    recorder, build, stop_key, background = env
    stop = threading.Event()

    async def run():
        agent, model = build(ScriptedModel(recorder))
        await agent.invoke_async("Make the deck.", invocation_state={stop_key: stop})
        await _until(lambda: len(_composer_writes(recorder)) >= 2, timeout=10)
        await background.cancel_all(agent)
        await _until(lambda: background.undelivered(agent), timeout=2)
        await agent.invoke_async(None, invocation_state={stop_key: stop})
        return model

    model = asyncio.run(run())

    (delivered,) = background.delivered(model.calls[-1]["messages"][-1])
    assert delivered["status"] == "cancelled"
    assert background.result_text(delivered) == ""


def test_the_stop_alone_ends_the_task_with_a_cancelled_report(env):
    recorder, build, stop_key, background = env
    stop = threading.Event()

    async def run():
        agent, _ = build(ScriptedModel(recorder))
        await agent.invoke_async("Make the deck.", invocation_state={stop_key: stop})
        await _until(lambda: len(_composer_writes(recorder)) >= 2, timeout=10)
        stop.set()
        started = time.monotonic()
        await _until(lambda: background.undelivered(agent), timeout=2)
        return agent, time.monotonic() - started

    agent, took = asyncio.run(run())

    assert took < 1.0
    (task,) = background.undelivered(agent)
    assert task["status"] == "completed"
    assert json.loads(background.result_text(task))["status"] == "cancelled"


def _assigned(messages) -> list[str]:
    for m in messages:
        for b in m["content"]:
            if b.get("toolUse", {}).get("name") == "start_composing":
                return b["toolUse"]["input"]["assigned_slugs"]
    return []


def _repeating_composer(messages):
    """Repeats one call whose result never changes, so the repeat guard stops it."""
    return ("tool", "write_slide", {"slug": "x"})


def _compose_report(env, composer_policy) -> dict:
    recorder, build, stop_key, background = env
    stop = threading.Event()

    async def run():
        agent, _ = build(PolicyModel(composer_policy))
        await agent.invoke_async("Make the deck.", invocation_state={stop_key: stop})
        await _until(lambda: background.undelivered(agent), timeout=10)
        return agent

    agent = asyncio.run(run())
    (task,) = background.undelivered(agent)
    return json.loads(background.result_text(task))


def test_a_group_stopped_by_the_repeat_guard_is_a_failed_group(env):
    def policy(messages):
        return _repeating_composer(messages) if _assigned(messages) == ["a"] else _finishing_composer(messages)

    report = _compose_report(env, policy)

    assert report["status"] == "partial"
    assert report["generated_slides"] == ["b"]
    (failed,) = report["failed_groups"]
    assert failed["slugs"] == ["a"] and failed["instruction"] == "Compose."
    assert failed["error"].startswith("stopped by the repeat guard: fingerprint ")
    assert "a" in report["notice"] and report["outline_check"]["missing"] == ["a"]


def test_a_compose_whose_every_group_the_guard_stopped_has_failed(env):
    report = _compose_report(env, _repeating_composer)

    assert report["status"] == "failed" and report["generated_slides"] == []
    assert sorted(s for g in report["failed_groups"] for s in g["slugs"]) == ["a", "b"]


def test_a_composer_runs_its_tool_calls_one_at_a_time(env, monkeypatch):
    from strands.tools.executors import SequentialToolExecutor

    composer_module = load("modes.composer")
    built: list = []

    class RecordingAgent(Agent):
        def __init__(self, **kwargs):
            super().__init__(**kwargs)
            built.append(self)

    monkeypatch.setattr(composer_module, "Agent", RecordingAgent)

    report = _compose_report(env, _finishing_composer)

    assert report["status"] == "completed"
    assert len(built) == 2
    assert all(isinstance(agent.tool_executor, SequentialToolExecutor) for agent in built)
