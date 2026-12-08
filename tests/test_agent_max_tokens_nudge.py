# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""NudgeAfterMaxTokens (agent/message_hooks.py) on a real Strands Agent.

Background (deck 9cafb914, 2026-12-08): a composer's model call stopped at
max_tokens while writing a run_python call. Strands replaced the tool call with
error text, added the reply to the history and raised; the composer's retries
called the agent again with the history ending in that assistant message, a
prefill, which Claude Sonnet 5.5 rejects. The hook keeps the reply, adds a user
message saying it was cut off, and lets the model go on.
"""

import json
import logging

import pytest
from strands import Agent, tool
from strands.hooks import MessageAddedEvent
from strands.models import Model

from agent_modules import load


def _hooks():
    return load("message_hooks")


def _errors():
    return load("errors")


class _Model(Model):
    """Replies per call from a script: "tool_max" (thinking, text and a tool call to
    ``noop``, cut at max_tokens), "text_max" (text, max_tokens), "thinking" (reasoning
    only, max_tokens), "tool" (a call to ``noop``) or "text" (end_turn). Records the
    role of the last message of every request."""

    def __init__(self, script):
        self.script = list(script)
        self.calls = 0
        self.last_roles = []

    def update_config(self, **model_config):
        pass

    def get_config(self):
        return {}

    async def structured_output(self, output_model, prompt, system_prompt=None, **kwargs):
        raise NotImplementedError
        yield  # pragma: no cover

    async def stream(self, messages, tool_specs=None, system_prompt=None, **kwargs):
        self.calls += 1
        self.last_roles.append(messages[-1]["role"])
        kind = self.script.pop(0)
        yield {"messageStart": {"role": "assistant"}}
        if kind in ("thinking", "tool_max"):
            yield {"contentBlockStart": {"start": {}}}
            yield {"contentBlockDelta": {"delta": {"reasoningContent": {"text": ""}}}}
            yield {"contentBlockDelta": {"delta": {"reasoningContent": {"signature": "sig"}}}}
            yield {"contentBlockStop": {}}
        if kind == "tool_max":
            yield {"contentBlockStart": {"start": {}}}
            yield {"contentBlockDelta": {"delta": {"text": "Drawing the figure."}}}
            yield {"contentBlockStop": {}}
            yield {"contentBlockStart": {"start": {"toolUse": {"toolUseId": f"t{self.calls}", "name": "noop"}}}}
            yield {"contentBlockDelta": {"delta": {"toolUse": {"input": json.dumps({"n": self.calls})}}}}
            yield {"contentBlockStop": {}}
        if kind in ("thinking", "tool_max"):
            yield {"messageStop": {"stopReason": "max_tokens"}}
        elif kind == "tool":
            yield {"contentBlockStart": {"start": {"toolUse": {"toolUseId": f"t{self.calls}", "name": "noop"}}}}
            yield {"contentBlockDelta": {"delta": {"toolUse": {"input": json.dumps({"n": self.calls})}}}}
            yield {"contentBlockStop": {}}
            yield {"messageStop": {"stopReason": "tool_use"}}
        else:
            yield {"contentBlockStart": {"start": {}}}
            yield {"contentBlockDelta": {"delta": {"text": "done"}}}
            yield {"contentBlockStop": {}}
            yield {"messageStop": {"stopReason": "max_tokens" if kind == "text_max" else "end_turn"}}
        yield {"metadata": {"usage": {"inputTokens": 1, "outputTokens": 7, "totalTokens": 8},
                            "metrics": {"latencyMs": 1}}}


RUNS = []


@tool
def noop(n: int) -> str:
    """Do nothing."""
    RUNS.append(n)
    return "ok"


def _agent(script, max_retries=2):
    RUNS.clear()
    model = _Model(script)
    hooks = _hooks()
    agent = Agent(
        model=model, tools=[noop], callback_handler=None,
        hooks=[hooks.DiscardThinkingOnlyMaxTokens(max_retries=max_retries),
               hooks.NudgeAfterMaxTokens(max_retries=max_retries)],
        trace_attributes={"user.id": "u1", "session.id": "s1", "purpose": "compose"},
    )
    return agent, model


def _texts(message):
    return [b["text"] for b in message["content"] if "text" in b]


def _log_lines(caplog):
    return [json.loads(r.getMessage()) for r in caplog.records
            if r.name == "sdpm.agent" and "max_tokens_nudge" in r.getMessage()]


def test_a_cut_off_tool_call_is_nudged_and_the_turn_goes_on(caplog):
    caplog.set_level(logging.WARNING, logger="sdpm.agent")
    agent, model = _agent(["tool_max", "tool", "text"])

    result = agent("hi")

    assert str(result).strip() == "done"
    assert model.calls == 3
    # Never a request whose history ends with an assistant message (a prefill).
    assert model.last_roles == ["user", "user", "user"]
    # The cut-off call never ran; the one after the nudge did.
    assert RUNS == [2]
    roles = [m["role"] for m in agent.messages]
    assert roles == ["user", "assistant", "user", "assistant", "user", "assistant"]
    cut, nudge = agent.messages[1], agent.messages[2]
    assert not _hooks().has_tool_use(cut)
    assert any("reasoningContent" in b for b in cut["content"])
    assert "Drawing the figure." in _texts(cut)
    assert _texts(nudge) == [_hooks().NUDGE_AFTER_TOOL_CALLS]
    [line] = _log_lines(caplog)
    assert line["outcome"] == "retry" and line["attempt"] == 1 and line["tool_calls"] is True
    assert line["user_id"] == "u1" and line["session_id"] == "s1"


def test_cut_off_text_is_nudged_to_continue():
    agent, model = _agent(["text_max", "text"])

    result = agent("hi")

    assert str(result).strip() == "done"
    assert model.last_roles == ["user", "user"]
    assert _texts(agent.messages[2]) == [_hooks().NUDGE_AFTER_TEXT]


def test_the_added_messages_reach_session_persistence():
    agent, _ = _agent(["tool_max", "text"])
    added = []
    agent.hooks.add_callback(MessageAddedEvent, lambda event: added.append(event.message["role"]))

    agent("hi")

    assert added == ["user", "assistant", "user", "assistant"]


def test_past_the_limit_it_fails_with_the_history_ending_in_the_nudge(caplog):
    caplog.set_level(logging.WARNING, logger="sdpm.agent")
    agent, model = _agent(["tool_max", "tool_max", "tool_max"], max_retries=2)

    with pytest.raises(_hooks().NudgeMaxTokensError) as exc_info:
        agent("hi")

    assert model.calls == 3
    assert model.last_roles == ["user", "user", "user"]
    assert RUNS == []
    assert agent.messages[-1]["role"] == "user"
    assert _texts(agent.messages[-1]) == [_hooks().NUDGE_AFTER_TOOL_CALLS]
    assert [line["outcome"] for line in _log_lines(caplog)] == ["retry", "retry", "gave_up"]
    assert _errors().classify_error(exc_info.value) == _errors().MAX_OUTPUT


def test_after_giving_up_the_agent_can_be_called_again():
    agent, model = _agent(["tool_max", "tool_max", "text"], max_retries=1)

    with pytest.raises(_hooks().NudgeMaxTokensError):
        agent("hi")
    result = agent(None)  # what the composer's retry does

    assert str(result).strip() == "done"
    assert model.last_roles[-1] == "user"


def test_the_attempt_count_belongs_to_one_model_call():
    # One nudge allowed; a normal reply in between starts the count again.
    agent, model = _agent(["tool_max", "tool", "tool_max", "text"], max_retries=1)

    result = agent("hi")

    assert str(result).strip() == "done"
    assert model.calls == 4


def test_thinking_only_is_left_to_the_discard_hook():
    agent, model = _agent(["thinking", "text"])

    result = agent("hi")

    assert str(result).strip() == "done"
    assert [m["role"] for m in agent.messages] == ["user", "assistant"]
    assert not any(_hooks().NUDGE_AFTER_TEXT in _texts(m) for m in agent.messages)
