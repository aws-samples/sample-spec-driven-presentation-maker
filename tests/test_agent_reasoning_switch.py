# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""A model change sends the next model no encrypted reasoning another model wrote
(agent/message_hooks.py DropForeignRedactedReasoning).

Amazon Ergo-1.0 puts an encrypted reasoning block (``reasoningContent.redactedContent``) in
every reply. Memory keeps it, a model change builds a new Agent from Memory
(agent/session_handle.py), and Strands 1.63 sends that block to every model whose id names
no DeepSeek model. On Bedrock, Claude Sonnet 4.6 and Kimi K3 rejected such a request on
every turn after the switch. Here a scripted model streams the block as Bedrock does; the
requests are built by the real BedrockModel request builder, offline.
"""
import asyncio
import copy
import json
import threading
import uuid
from collections.abc import AsyncIterator
from typing import Any

import pytest
from strands import Agent
from strands.models import BedrockModel, Model

from agent_memory_fake import FakeMemoryStore, patch_memory
from agent_modules import load

ERGO = "global.amazon.ergo-1.0"
SONNET = "global.anthropic.claude-sonnet-4-6"
KIMI = "global.moonshotai.kimi-k3"
SEALED = b"\x8a\x01sealed-by-ergo"


class ReasoningModel(Model):
    """Answers every call with a reasoning block and a text block, streamed as Bedrock does.

    ``kind`` is "redacted" (Ergo's encrypted block) or "text" (Kimi K3's readable one).
    Records each call's messages, and each request the real BedrockModel would send."""

    def __init__(self, model_id: str, kind: str = "redacted") -> None:
        self.config = {"model_id": model_id}
        self.kind = kind
        self.calls: list[list[dict[str, Any]]] = []
        self.requests: list[dict[str, Any]] = []
        self._bedrock = BedrockModel(model_id=model_id, region_name="us-west-2")

    def update_config(self, **model_config: Any) -> None:
        self.config.update(model_config)

    def get_config(self) -> dict[str, Any]:
        return self.config

    async def structured_output(self, output_model: Any, prompt: Any, system_prompt: Any = None,
                                **kwargs: Any) -> AsyncIterator[dict[str, Any]]:
        raise NotImplementedError
        yield  # pragma: no cover

    async def stream(self, messages: list[dict[str, Any]], tool_specs: list[dict[str, Any]] | None = None,
                     system_prompt: str | None = None, **kwargs: Any) -> AsyncIterator[dict[str, Any]]:
        self.calls.append(copy.deepcopy(messages))
        self.requests.append(self._bedrock.format_request(messages, tool_specs, [{"text": "system"}]))
        yield {"messageStart": {"role": "assistant"}}
        if self.kind == "redacted":
            yield {"contentBlockDelta": {"delta": {"reasoningContent": {"redactedContent": SEALED}}}}
        else:
            yield {"contentBlockDelta": {"delta": {"reasoningContent": {"text": "Thinking it over."}}}}
        yield {"contentBlockStop": {}}
        yield {"contentBlockDelta": {"delta": {"text": f"Answer from {self.config['model_id']}."}}}
        yield {"contentBlockStop": {}}
        yield {"messageStop": {"stopReason": "end_turn"}}


@pytest.fixture
def memory(monkeypatch: pytest.MonkeyPatch) -> FakeMemoryStore:
    resilience = load("resilience")
    monkeypatch.setattr(resilience, "_writes_closed", threading.Event())
    return patch_memory(monkeypatch)


def _manager(session_id: str) -> Any:
    """The repo's Memory session manager on ``session_id`` (stop_guard.GatedMemorySessionManager)."""
    from bedrock_agentcore.memory.integrations.strands.config import AgentCoreMemoryConfig

    return load("stop_guard").GatedMemorySessionManager(
        agentcore_memory_config=AgentCoreMemoryConfig(memory_id="mem-test", session_id=session_id, actor_id="user-1"),
        region_name="us-east-1",
    )


def _agent(model: Model, session_id: str, guard: bool = True) -> Agent:
    """An Agent on ``session_id`` of the in-memory Memory, as a model change builds it."""
    hooks = load("message_hooks")
    return Agent(model=model, session_manager=_manager(session_id), callback_handler=None,
                 hooks=[hooks.DiscardThinkingOnlyMaxTokens(), hooks.NudgeAfterMaxTokens()],
                 plugins=[hooks.DropForeignRedactedReasoning()] if guard else [])


def _reasoning(messages: list[dict[str, Any]]) -> list[str]:
    """The kind of each reasoning block in ``messages``, oldest first."""
    kinds = []
    for message in messages:
        for block in message["content"]:
            reasoning = block.get("reasoningContent")
            if reasoning is not None:
                kinds.append("redacted" if "redactedContent" in reasoning else "text")
    return kinds


def _switch(memory: FakeMemoryStore, first: Model, then: Model, guard: bool = True) -> tuple[Agent, Agent]:
    sid = f"s-{uuid.uuid4().hex}"
    before = _agent(first, sid, guard)
    asyncio.run(before.invoke_async("What makes a slide title good?"))
    after = _agent(then, sid, guard)
    asyncio.run(after.invoke_async("And a subtitle?"))
    return before, after


def test_a_reply_with_encrypted_reasoning_records_its_writer_in_memory(memory: FakeMemoryStore) -> None:
    hooks = load("message_hooks")
    sid = f"s-{uuid.uuid4().hex}"
    asyncio.run(_agent(ReasoningModel(ERGO), sid).invoke_async("hi"))

    restored = _agent(ReasoningModel(SONNET), sid).messages
    assert [hooks.written_by(m) for m in restored] == [None, ERGO]
    assert restored[1]["content"][0] == {"reasoningContent": {"redactedContent": SEALED}}


# Every model a chat can switch to from Ergo. Listed here rather than read from
# agent/model_profiles.py at collection time, which would import the agent's `tools` package
# ahead of servers/remote's (tests/agent_modules.py); the next test checks the two agree.
OTHER_MODELS = [
    "global.anthropic.claude-opus-5-6",
    "global.anthropic.claude-sonnet-5-6",
    "global.anthropic.claude-opus-5-5",
    "global.anthropic.claude-sonnet-5-5",
    "global.anthropic.claude-sonnet-5",
    "global.anthropic.claude-opus-4-8",
    "global.anthropic.claude-opus-4-7",
    "global.anthropic.claude-opus-4-6-v1",
    "global.anthropic.claude-sonnet-4-6",
    "global.anthropic.claude-haiku-5-5",
    "global.anthropic.claude-haiku-4-5-20251001-v1:0",
    "global.openai.gpt-6-astra",
    "global.openai.gpt-6.1-sol",
    "global.openai.gpt-6-sol",
    "global.openai.gpt-6-luna",
    "global.openai.gpt-5.6-terra",
    "global.moonshotai.kimi-k3",
]


def test_the_switch_targets_are_every_other_registered_model() -> None:
    registered = [model_id for model_id in load("model_profiles").MODEL_PROFILES if model_id != ERGO]
    assert sorted(OTHER_MODELS) == sorted(registered)


@pytest.mark.parametrize("target", OTHER_MODELS)
def test_after_a_switch_away_from_ergo_the_new_model_is_sent_no_ergo_reasoning(
    memory: FakeMemoryStore, target: str,
) -> None:
    ergo, then = ReasoningModel(ERGO), ReasoningModel(target)
    _, after = _switch(memory, ergo, then)

    request = then.requests[-1]
    assert "redactedContent" not in json.dumps(request["messages"], default=str)
    assert request["messages"][1] == {"role": "assistant", "content": [{"text": f"Answer from {ERGO}."}]}
    # The history and Memory keep Ergo's block.
    assert _reasoning(after.messages) == ["redacted", "redacted"]


class BlankReplyModel(ReasoningModel):
    """Ergo's encrypted reasoning, then a text block that is only a newline."""

    def __init__(self, model_id: str, stop_reason: str = "end_turn") -> None:
        super().__init__(model_id)
        self.stop_reason = stop_reason

    async def stream(self, messages: list[dict[str, Any]], tool_specs: list[dict[str, Any]] | None = None,
                     system_prompt: str | None = None, **kwargs: Any) -> AsyncIterator[dict[str, Any]]:
        self.calls.append(copy.deepcopy(messages))
        self.requests.append(self._bedrock.format_request(messages, tool_specs, [{"text": "system"}]))
        yield {"messageStart": {"role": "assistant"}}
        yield {"contentBlockDelta": {"delta": {"reasoningContent": {"redactedContent": SEALED}}}}
        yield {"contentBlockStop": {}}
        yield {"contentBlockDelta": {"delta": {"text": "\n"}}}
        yield {"contentBlockStop": {}}
        yield {"messageStop": {"stopReason": self.stop_reason}}


def test_a_reply_with_only_blank_text_is_sent_without_ergo_reasoning(memory: FakeMemoryStore) -> None:
    """Memory drops a blank text block, so the restored reply is Ergo's block alone. The
    new model is sent the reply as blank text, which keeps the turn."""
    hooks = load("message_hooks")
    sonnet = ReasoningModel(SONNET)
    _, after = _switch(memory, BlankReplyModel(ERGO), sonnet)

    assert after.messages[1]["content"] == [{"reasoningContent": {"redactedContent": SEALED}}]
    assert sonnet.requests[-1]["messages"][1] == {"role": "assistant", "content": [{"text": hooks.BLANK_TEXT}]}


def test_a_reply_kept_after_the_output_limit_records_its_writer(memory: FakeMemoryStore) -> None:
    """A reply cut off at max_tokens with text is kept by NudgeAfterMaxTokens, as a recovered
    copy; that copy records Ergo too, and the next model is sent no Ergo reasoning."""
    hooks = load("message_hooks")
    sid = f"s-{uuid.uuid4().hex}"
    cut = BlankReplyModel(ERGO, stop_reason="max_tokens")
    agent = Agent(model=cut, session_manager=_manager(sid), callback_handler=None,
                  hooks=[hooks.NudgeAfterMaxTokens(max_retries=0)],
                  plugins=[hooks.DropForeignRedactedReasoning()])
    with pytest.raises(hooks.NudgeMaxTokensError):
        asyncio.run(agent.invoke_async("write a long answer"))
    kimi = ReasoningModel(KIMI, kind="text")
    after = _agent(kimi, sid)
    asyncio.run(after.invoke_async("go on"))

    assert [hooks.written_by(m) for m in after.messages[:3]] == [None, ERGO, None]
    assert "redactedContent" not in json.dumps(kimi.requests[-1]["messages"], default=str)


def test_without_the_guard_the_new_model_is_sent_ergo_reasoning(memory: FakeMemoryStore) -> None:
    """What Claude and Kimi K3 rejected on Bedrock: Strands passes the block on."""
    sonnet = ReasoningModel(SONNET)
    _switch(memory, ReasoningModel(ERGO), sonnet, guard=False)

    assert "redactedContent" in json.dumps(sonnet.requests[-1]["messages"], default=str)


def test_after_a_switch_back_ergo_is_sent_its_own_reasoning(memory: FakeMemoryStore) -> None:
    sid = f"s-{uuid.uuid4().hex}"
    asyncio.run(_agent(ReasoningModel(ERGO), sid).invoke_async("one"))
    asyncio.run(_agent(ReasoningModel(SONNET), sid).invoke_async("two"))
    back = ReasoningModel(ERGO)
    asyncio.run(_agent(back, sid).invoke_async("three"))

    messages = back.requests[-1]["messages"]
    assert [_reasoning([m]) for m in messages if m["role"] == "assistant"] == [["redacted"], []]


def test_readable_reasoning_is_left_to_strands(memory: FakeMemoryStore) -> None:
    """Kimi K3's readable reasoning records no writer and reaches Ergo as before (Bedrock
    accepted it); Strands drops it for Claude, which rejects unsigned reasoning."""
    hooks = load("message_hooks")
    ergo = ReasoningModel(ERGO)
    before, _ = _switch(memory, ReasoningModel(KIMI, kind="text"), ergo)

    assert hooks.written_by(before.messages[1]) is None
    assert _reasoning([ergo.requests[-1]["messages"][1]]) == ["text"]


def test_a_session_with_no_encrypted_reasoning_is_sent_as_before(memory: FakeMemoryStore) -> None:
    kimi, guarded = ReasoningModel(KIMI, kind="text"), ReasoningModel(SONNET)
    _switch(memory, kimi, guarded)
    plain_kimi, unguarded = ReasoningModel(KIMI, kind="text"), ReasoningModel(SONNET)
    _switch(memory, plain_kimi, unguarded, guard=False)

    assert guarded.requests[-1]["messages"] == unguarded.requests[-1]["messages"]


def test_the_drop_leaves_unrecorded_and_user_messages_alone_and_keeps_every_turn() -> None:
    hooks = load("message_hooks")
    sealed = {"reasoningContent": {"redactedContent": SEALED}}
    by_ergo = {"custom": {hooks.WRITER_KEY: {"model_id": ERGO}}}
    messages = [
        {"role": "assistant", "content": [sealed, {"text": "unrecorded"}]},
        {"role": "assistant", "content": [sealed], "metadata": by_ergo},
        {"role": "assistant", "content": [sealed, {"text": "by Ergo"}], "metadata": by_ergo},
        {"role": "user", "content": [sealed, {"text": "a user message"}], "metadata": by_ergo},
    ]
    original = copy.deepcopy(messages)

    assert hooks.drop_foreign_redacted_reasoning(messages, ERGO) == 0
    assert messages == original
    assert hooks.drop_foreign_redacted_reasoning(messages, SONNET) == 2
    assert [m["content"] for m in messages] == [
        original[0]["content"], [{"text": hooks.BLANK_TEXT}], [{"text": "by Ergo"}], original[3]["content"],
    ]
