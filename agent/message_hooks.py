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
"""

import json
import logging
import os
from typing import Any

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
    attrs = getattr(event.agent, "trace_attributes", None) or {}
    logger.warning(json.dumps({
        "kind": "thinking_only_max_tokens",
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
    }))
