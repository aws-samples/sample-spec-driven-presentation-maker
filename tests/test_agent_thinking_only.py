# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""DiscardThinkingOnlyMaxTokens (agent/message_hooks.py) on a real Strands Agent.

Background (deck 5ab14df4, 2026-12-08): a composer's model call spent the whole
max_tokens budget on thinking and stopped with nothing but a reasoning block.
Strands added that message to the history, and every later request failed with
"The final block in an assistant message cannot be `thinking`", retries included.
"""

import json
import logging

import pytest
from strands import Agent, tool
from strands.models import Model
from strands.types.exceptions import MaxTokensReachedException

from agent_modules import load



def _hooks():
    return load("message_hooks")


def _errors():
    return load("errors")


class _Model(Model):
    """Replies per call from a script: "thinking" (reasoning only, max_tokens),
    "text_max" (text, max_tokens), "tool" (a call to ``noop``) or "text" (end_turn)."""

    def __init__(self, script):
        self.script = list(script)
        self.calls = 0

    def update_config(self, **model_config):
        pass

    def get_config(self):
        return {}

    async def structured_output(self, output_model, prompt, system_prompt=None, **kwargs):
        raise NotImplementedError
        yield  # pragma: no cover

    async def stream(self, messages, tool_specs=None, system_prompt=None, **kwargs):
        self.calls += 1
        kind = self.script.pop(0)
        yield {"messageStart": {"role": "assistant"}}
        if kind == "thinking":
            yield {"contentBlockStart": {"start": {}}}
            yield {"contentBlockDelta": {"delta": {"reasoningContent": {"text": ""}}}}
            yield {"contentBlockDelta": {"delta": {"reasoningContent": {"signature": "sig"}}}}
            yield {"contentBlockStop": {}}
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


@tool
def noop(n: int) -> str:
    """Do nothing."""
    return "ok"


def _agent(script, max_retries=2):
    model = _Model(script)
    agent = Agent(
        model=model, tools=[noop], callback_handler=None,
        hooks=[_hooks().DiscardThinkingOnlyMaxTokens(max_retries=max_retries)],
        trace_attributes={"user.id": "u1", "session.id": "s1", "purpose": "compose"},
    )
    return agent, model


def _thinking_only_messages(agent):
    return [m for m in agent.messages if m["role"] == "assistant" and _hooks().is_thinking_only(m)]


def _log_lines(caplog):
    return [json.loads(r.getMessage()) for r in caplog.records
            if r.name == "sdpm.agent" and "thinking_only_max_tokens" in r.getMessage()]


def test_discarded_response_never_reaches_history_and_the_call_goes_on(caplog):
    caplog.set_level(logging.WARNING, logger="sdpm.agent")
    agent, model = _agent(["thinking", "text"])

    result = agent("hi")

    assert str(result).strip() == "done"
    assert model.calls == 2
    assert _thinking_only_messages(agent) == []
    assert [m["role"] for m in agent.messages] == ["user", "assistant"]
    [line] = _log_lines(caplog)
    assert line["outcome"] == "retry"
    assert line["attempt"] == 1
    assert line["user_id"] == "u1" and line["session_id"] == "s1"
    assert line["output"] == 7


def test_past_the_limit_it_fails_and_leaves_the_history_as_it_was(caplog):
    caplog.set_level(logging.WARNING, logger="sdpm.agent")
    agent, model = _agent(["thinking", "thinking", "thinking"], max_retries=2)

    with pytest.raises(_hooks().ThinkingOnlyMaxTokensError):
        agent("hi")

    assert model.calls == 3
    assert _thinking_only_messages(agent) == []
    assert agent.messages[-1]["role"] == "user"
    assert [line["outcome"] for line in _log_lines(caplog)] == ["retry", "retry", "gave_up"]


def test_after_giving_up_the_agent_can_be_called_again():
    agent, model = _agent(["thinking", "thinking", "text"], max_retries=1)

    with pytest.raises(_hooks().ThinkingOnlyMaxTokensError):
        agent("hi")
    result = agent("again")

    assert str(result).strip() == "done"
    assert _thinking_only_messages(agent) == []


def test_the_attempt_count_belongs_to_one_model_call():
    # One retry allowed; a tool call in between starts the count again.
    agent, model = _agent(["thinking", "tool", "thinking", "text"], max_retries=1)

    result = agent("hi")

    assert str(result).strip() == "done"
    assert model.calls == 4
    assert _thinking_only_messages(agent) == []


def test_max_tokens_with_text_is_left_to_strands():
    agent, model = _agent(["text_max"])

    with pytest.raises(MaxTokensReachedException) as exc_info:
        agent("hi")

    assert not isinstance(exc_info.value, _hooks().ThinkingOnlyMaxTokensError)
    assert model.calls == 1
    assert agent.messages[-1]["role"] == "assistant"


def test_is_thinking_only():
    assert _hooks().is_thinking_only({"role": "assistant", "content": [{"reasoningContent": {}}]})
    assert _hooks().is_thinking_only({"role": "assistant", "content": []})
    assert not _hooks().is_thinking_only({"role": "assistant", "content": [{"reasoningContent": {}}, {"text": "x"}]})
    assert not _hooks().is_thinking_only({"role": "assistant", "content": [{"toolUse": {}}]})


def test_the_error_is_reported_as_max_output():
    exc = _hooks().ThinkingOnlyMaxTokensError("Model stopped at the maximum token limit with only thinking")
    assert _errors().classify_error(exc) == _errors().MAX_OUTPUT
