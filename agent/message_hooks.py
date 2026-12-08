# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""Message hooks applied to every agent.

Two concerns:

- OpenAI GPT models on Bedrock Converse reject `image` blocks nested inside a
  `toolResult`, while accepting the identical block as a sibling of the
  `toolResult` in the same user message. Claude accepts both, so the rewrite is
  applied unconditionally rather than gated on a model capability flag — one
  shape for every model (``LiftToolResultImages``).
- A response that spends the whole output budget on thinking stops at
  ``max_tokens`` with nothing but reasoning blocks. Strands adds it to the
  history as it is, and every later request is then rejected ("The final block
  in an assistant message cannot be `thinking`"), retries included
  (``DiscardThinkingOnlyMaxTokens``).
- A response that stops at ``max_tokens`` with text or a tool call is kept, its
  tool calls replaced the way Strands does it, and a user message telling the
  model what happened follows it, so the model goes on in the same turn. Left
  alone, the history would end with that assistant message and the next
  request would be a prefill, which Claude rejects (``NudgeAfterMaxTokens``).
"""

import json
import logging
import os
from typing import Any

from strands.event_loop._recover_message_on_max_tokens_reached import recover_message_on_max_tokens_reached
from strands.hooks import AfterModelCallEvent, BeforeInvocationEvent, BeforeModelCallEvent, HookProvider, HookRegistry
from strands.types.exceptions import MaxTokensReachedException

logger = logging.getLogger("sdpm.agent")

_PLACEHOLDER = "(image returned by the tool; see the attached image below)"


def lift_tool_result_images(messages: list[dict[str, Any]]) -> int:
    """Move `image` blocks out of `toolResult` into the enclosing user message.

    GPT models on Bedrock Converse fail with
    ``ValidationException: This model doesn't support the image field for user
    messages`` when an image is nested inside a ``toolResult``. Moving the block
    up one level keeps the image visible to the model and is accepted by both
    GPT and Claude.

    Images already sitting directly in a user message (e.g. user attachments)
    are left alone. The function is idempotent: a second pass moves nothing.

    Args:
        messages: Conversation messages, mutated in place.

    Returns:
        Number of image blocks moved.
    """
    moved = 0
    for msg in messages:
        if msg.get("role") != "user":
            continue
        content = msg.get("content")
        if not isinstance(content, list):
            continue
        lifted: list[dict[str, Any]] = []
        for block in content:
            if not isinstance(block, dict):
                continue
            tool_result = block.get("toolResult")
            if not isinstance(tool_result, dict):
                continue
            inner_content = tool_result.get("content")
            if not isinstance(inner_content, list):
                continue
            kept = []
            found = []
            for inner in inner_content:
                if isinstance(inner, dict) and "image" in inner:
                    found.append(inner)
                else:
                    kept.append(inner)
            if found:
                # A toolResult must not end up with empty content.
                tool_result["content"] = kept or [{"text": _PLACEHOLDER}]
                lifted.extend(found)
        if lifted:
            content.extend(lifted)
            moved += len(lifted)
    return moved


class LiftToolResultImages(HookProvider):
    """Normalize tool-result images before every model call.

    Registered on ``BeforeModelCallEvent`` rather than ``MessageAddedEvent`` so
    that it also covers messages the framework did not add itself — pre-seeded
    history (the composer passes ``messages=list(composer_history)``) and
    session-restored history. Runs on every model call and is idempotent.
    """

    def register_hooks(self, registry: HookRegistry, **kwargs: Any) -> None:
        """Register the before-model-call callback."""
        registry.add_callback(BeforeModelCallEvent, self._on_before_model_call)

    def _on_before_model_call(self, event: BeforeModelCallEvent) -> None:
        lift_tool_result_images(event.agent.messages)



# How many thinking-only max_tokens responses one model call may discard before
# it fails. Each retry is a fresh sample of the same request (thinking runs at
# temperature 1), so it usually comes back with a tool call or text.
THINKING_ONLY_MAX_RETRIES = int(os.environ.get("THINKING_ONLY_MAX_RETRIES", "2"))


class ThinkingOnlyMaxTokensError(MaxTokensReachedException):
    """The model kept stopping at max_tokens with only thinking, past the retry limit.

    Raised from the hook before Strands adds the response to the history, so the
    history still ends where it did before the call and the agent can be called
    again. The message carries "maximum token limit" so ``errors.classify_error``
    reports it as ``max_output``.
    """


def is_thinking_only(message: dict[str, Any]) -> bool:
    """True when an assistant message holds no block other than reasoning (or none at all)."""
    content = message.get("content") or []
    return all(isinstance(block, dict) and set(block) == {"reasoningContent"} for block in content)


class DiscardThinkingOnlyMaxTokens(HookProvider):
    """Discard a response that stopped at max_tokens with only thinking, and call the model again.

    A message whose last block is thinking is invalid input for every later
    request, so it must never reach the history. ``AfterModelCallEvent.retry``
    drops the response before Strands appends it. Past ``max_retries`` the hook
    raises ``ThinkingOnlyMaxTokensError`` instead, which also keeps the response
    out of the history. A max_tokens response with text or a tool call is left to
    Strands (it truncates tool calls and keeps the text).

    The attempt count belongs to one model call: any other response, an error,
    or a new invocation starts it again.
    """

    def __init__(self, max_retries: int | None = None):
        self.max_retries = THINKING_ONLY_MAX_RETRIES if max_retries is None else max_retries
        self._attempts = 0

    def register_hooks(self, registry: HookRegistry, **kwargs: Any) -> None:
        """Register the after-model-call check and the per-invocation reset."""
        registry.add_callback(BeforeInvocationEvent, self._reset)
        registry.add_callback(AfterModelCallEvent, self._on_after_model_call)

    def _reset(self, event: BeforeInvocationEvent) -> None:
        self._attempts = 0

    def _on_after_model_call(self, event: AfterModelCallEvent) -> None:
        response = event.stop_response
        if response is None:  # the call raised (our own error included)
            return
        if response.stop_reason != "max_tokens" or not is_thinking_only(response.message):
            self._attempts = 0
            return
        usage = (response.message.get("metadata") or {}).get("usage") or {}
        if self._attempts < self.max_retries:
            self._attempts += 1
            _log_thinking_only(event, "retry", self._attempts, usage)
            event.retry = True
            return
        attempts = self._attempts + 1
        self._attempts = 0
        _log_thinking_only(event, "gave_up", attempts, usage)
        raise ThinkingOnlyMaxTokensError(
            f"Model stopped at the maximum token limit with only thinking, {attempts} times in a row; "
            "the responses were discarded and the conversation history is unchanged."
        )


def _log_thinking_only(event: AfterModelCallEvent, outcome: str, attempt: int, usage: dict) -> None:
    """One structured line per discarded response, countable in CloudWatch."""
    _log_max_tokens(event, "thinking_only_max_tokens", outcome, attempt, usage)


def _log_max_tokens(event: AfterModelCallEvent, kind: str, outcome: str, attempt: int, usage: dict, **extra: Any) -> None:
    """One structured line per max_tokens response the hooks handled, countable in CloudWatch."""
    attrs = getattr(event.agent, "trace_attributes", None) or {}
    logger.warning(json.dumps({
        "kind": kind,
        "outcome": outcome,
        "attempt": attempt,
        "agent": getattr(event.agent, "name", None),
        "user_id": attrs.get("user.id"),
        "session_id": attrs.get("session.id"),
        "deck_id": attrs.get("deck.id"),
        "model_id": attrs.get("model.id"),
        "purpose": attrs.get("purpose"),
        "group_index": attrs.get("group.index"),
        "output": usage.get("outputTokens", 0),
        **extra,
    }))


# How many max_tokens responses in a row (with text or a tool call) one model call
# may answer with a nudge before it fails.
MAX_TOKENS_NUDGE_MAX_RETRIES = int(os.environ.get("MAX_TOKENS_NUDGE_MAX_RETRIES", "2"))

NUDGE_AFTER_TOOL_CALLS = (
    "Your previous reply hit the output token limit, so it was cut off. None of the tool calls "
    "in that reply ran. Write each one again from the beginning as complete, self-contained "
    "code, and keep it short: split the work into several smaller tool calls."
)
NUDGE_AFTER_TEXT = (
    "Your previous reply hit the output token limit, so it was cut off. "
    "Continue in shorter steps."
)


class NudgeMaxTokensError(MaxTokensReachedException):
    """The model kept stopping at max_tokens after being nudged, past the retry limit.

    The cut-off replies and the nudges are in the history, which ends with a user
    message, so the agent can be called again. The message carries "maximum token
    limit" so ``errors.classify_error`` reports it as ``max_output``.
    """


def has_tool_use(message: dict[str, Any]) -> bool:
    """True when an assistant message holds a toolUse block."""
    return any(isinstance(block, dict) and "toolUse" in block for block in message.get("content") or [])


class NudgeAfterMaxTokens(HookProvider):
    """Keep a max_tokens response that has text or a tool call, and nudge the model to go on.

    Strands would add the response with its tool calls replaced by error text and
    raise ``MaxTokensReachedException``; the history then ends with an assistant
    message, and calling the agent again sends a prefill, which Claude rejects.
    Instead the hook adds that same replaced response and a user message saying it
    was cut off (and, when it had tool calls, that none of them ran), then asks
    Strands to call the model again (``AfterModelCallEvent.retry``), which sends the
    history as it is now. Past ``max_retries`` it raises ``NudgeMaxTokensError``
    after adding them, so the history still ends with the user message.

    Thinking-only responses are left to ``DiscardThinkingOnlyMaxTokens``: kept in the
    history, a cut-off thinking block often makes the next reply come back empty
    (``content_filtered``). The attempt count belongs to one model call, as there.

    The messages go in through ``Agent._append_messages`` (Strands 1.63, private), the
    path Strands itself uses, so session persistence sees them.
    """

    def __init__(self, max_retries: int | None = None):
        self.max_retries = MAX_TOKENS_NUDGE_MAX_RETRIES if max_retries is None else max_retries
        self._attempts = 0

    def register_hooks(self, registry: HookRegistry, **kwargs: Any) -> None:
        """Register the after-model-call nudge and the per-invocation reset."""
        registry.add_callback(BeforeInvocationEvent, self._reset)
        registry.add_callback(AfterModelCallEvent, self._on_after_model_call)

    def _reset(self, event: BeforeInvocationEvent) -> None:
        self._attempts = 0

    async def _on_after_model_call(self, event: AfterModelCallEvent) -> None:
        response = event.stop_response
        if response is None:  # the call raised (our own error included)
            return
        if response.stop_reason != "max_tokens" or is_thinking_only(response.message):
            if response.stop_reason != "max_tokens":
                self._attempts = 0
            return
        tool_calls = has_tool_use(response.message)
        nudge = NUDGE_AFTER_TOOL_CALLS if tool_calls else NUDGE_AFTER_TEXT
        await event.agent._append_messages(
            recover_message_on_max_tokens_reached(response.message),
            {"role": "user", "content": [{"text": nudge}]},
            invocation_context=getattr(event, "invocation_context", None),
        )
        usage = (response.message.get("metadata") or {}).get("usage") or {}
        if self._attempts < self.max_retries:
            self._attempts += 1
            _log_max_tokens(event, "max_tokens_nudge", "retry", self._attempts, usage, tool_calls=tool_calls)
            event.retry = True
            return
        attempts = self._attempts + 1
        self._attempts = 0
        _log_max_tokens(event, "max_tokens_nudge", "gave_up", attempts, usage, tool_calls=tool_calls)
        raise NudgeMaxTokensError(
            f"Model stopped at the maximum token limit {attempts} times in a row after being nudged; "
            "the cut-off replies and the nudges are in the conversation history, which ends with the nudge."
        )
