# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""Message hooks applied to the agents.

Five concerns:

- OpenAI GPT models on Bedrock Converse reject `image` blocks nested inside a
  `toolResult`, while accepting the identical block as a sibling of the
  `toolResult` in the same user message. Claude accepts both, so the rewrite is
  applied unconditionally rather than gated on a model capability flag — one
  shape for every model (``LiftToolResultImages``).
- A model that reads text only (``ModelProfile.text_only``) rejects a request that
  carries an image, and tools put images in the history (``get_preview``,
  ``web_fetch``). That model is shown a short text note in place of each image; the
  history keeps the images. Only an agent on such a model gets this
  (``OmitImagesForTextOnlyModel``).
- Encrypted reasoning (a ``redactedContent`` block, which Amazon Ergo-1.0 puts in every
  reply) can be read only by the model that wrote it, and the history keeps it. After a
  model change the session's next model would be sent it, and Claude and Kimi K3 reject
  the request ("Invalid `data` in `redacted_thinking` block", "encrypted reasoning was
  created for a different account or provider"). A reply that carries such a block
  records the model that wrote it, and another model is sent the reply without the block
  (``DropForeignRedactedReasoning``).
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
from typing import TYPE_CHECKING, Any

from strands.event_loop._recover_message_on_max_tokens_reached import recover_message_on_max_tokens_reached
from strands.hooks import (
    AfterModelCallEvent,
    BeforeInvocationEvent,
    BeforeModelCallEvent,
    HookOrder,
    HookProvider,
    HookRegistry,
    MessageAddedEvent,
)
from strands.middleware.stages import InvokeModelContext, InvokeModelStage
from strands.plugins import Plugin
from strands.types.exceptions import MaxTokensReachedException

if TYPE_CHECKING:
    from strands import Agent

logger = logging.getLogger("sdpm.agent")

_PLACEHOLDER = "(image returned by the tool; see the attached image below)"

#: What a text-only model reads in place of each image.
IMAGE_OMITTED_NOTE = "(image omitted: this model cannot read images)"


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


def omit_images(messages: list[dict[str, Any]]) -> int:
    """Replace every `image` block in user messages with a short text note.

    For a model that reads text only (``ModelProfile.text_only``), which rejects a
    request that carries an image. Covers images directly in a user message (those
    ``lift_tool_result_images`` moved out of a ``toolResult``) and images still inside a
    ``toolResult``. Each image becomes ``{"text": IMAGE_OMITTED_NOTE}`` at the same
    position, so the other blocks keep their order and a ``toolResult`` never ends up
    with empty content. Assistant messages are left alone. The function is idempotent:
    a second pass replaces nothing.

    Args:
        messages: Conversation messages, mutated in place.

    Returns:
        Number of image blocks replaced.
    """
    replaced = 0
    for msg in messages:
        if msg.get("role") != "user":
            continue
        content = msg.get("content")
        if not isinstance(content, list):
            continue
        replaced += _replace_images(content)
        for block in content:
            if not isinstance(block, dict):
                continue
            tool_result = block.get("toolResult")
            if not isinstance(tool_result, dict):
                continue
            inner_content = tool_result.get("content")
            if isinstance(inner_content, list):
                replaced += _replace_images(inner_content)
    return replaced


def _replace_images(blocks: list[Any]) -> int:
    """Put the note in place of each image block of one content list; returns how many."""
    replaced = 0
    for index, block in enumerate(blocks):
        if isinstance(block, dict) and "image" in block:
            blocks[index] = {"text": IMAGE_OMITTED_NOTE}
            replaced += 1
    return replaced


class OmitImagesForTextOnlyModel(Plugin):
    """Show a text-only model a note in place of each image, and leave the history as it is.

    The handler runs on ``InvokeModelStage.Input``: after the BeforeModelCallEvent hooks
    (LiftToolResultImages) and after Strands has added any continuation input (a steer,
    a delivered background result), so it sees what the model is sent. It edits
    ``InvokeModelContext.messages``, the deep copy of the history Strands makes for this
    one call, and never ``agent.messages``.

    It does not rewrite ``agent.messages`` in place the way LiftToolResultImages does,
    because a message can be stored again after the rewrite: when a background result
    (a finished compose) is merged into the last user message, Strands announces the grown
    message again and the Memory session manager stores it again
    (``stop_guard.GatedMemorySessionManager``). Had the images of that message been
    replaced in place, Memory would keep the note instead of the image, and after a switch
    back to a vision model (a model change builds a new Agent from Memory,
    session_handle.py) the session would have lost the image and would read a note that no
    longer holds.
    """

    name = "sdpm-omit-images"

    def init_agent(self, agent: "Agent") -> None:
        """Register the model-input handler on ``agent``."""
        agent.add_middleware(InvokeModelStage.Input, self._on_model_input)

    def _on_model_input(self, context: InvokeModelContext) -> InvokeModelContext:
        # context.messages is this call's copy (see the class docstring); editing it in
        # place leaves agent.messages untouched.
        omit_images(context.messages)
        return context


#: The key in an assistant message's ``metadata.custom`` under which it records the model
#: that wrote it (``{"model_id": ...}``). Strands strips ``metadata`` before a model call,
#: and the session manager stores it with the message.
WRITER_KEY = "sdpm"

#: The text an assistant message gets when the drop leaves it empty: what Strands 1.63 sends
#: for an empty assistant message (``event_loop.streaming._normalize_messages``).
BLANK_TEXT = "[blank text]"


def written_by(message: dict[str, Any]) -> str | None:
    """The model id an assistant message records as its writer, or None when it records none."""
    metadata = message.get("metadata")
    custom = metadata.get("custom") if isinstance(metadata, dict) else None
    record = custom.get(WRITER_KEY) if isinstance(custom, dict) else None
    model_id = record.get("model_id") if isinstance(record, dict) else None
    return model_id if isinstance(model_id, str) and model_id else None


def drop_foreign_redacted_reasoning(messages: list[dict[str, Any]], model_id: str) -> int:
    """Drop the encrypted reasoning another model wrote from the assistant messages.

    A ``reasoningContent`` block holding ``redactedContent`` is removed from an assistant
    message whose recorded writer (``written_by``) is a model other than ``model_id``.
    Left as they are: a message that records no writer (stored before the record existed,
    or added by code rather than a model), and readable reasoning (``reasoningText``),
    which Strands already drops for a model that rejects it.

    A message the removal empties gets ``BLANK_TEXT`` instead, which keeps the turn and
    the alternation of roles. That message exists: a reply whose only text was blank (a
    newline) is restored from AgentCore Memory as its reasoning alone, because Memory
    removes blank text blocks when it stores and restores a message.

    Args:
        messages: Conversation messages, mutated in place.
        model_id: The model the messages are about to be sent to.

    Returns:
        Number of blocks removed.
    """
    dropped = 0
    for message in messages:
        if message.get("role") != "assistant":
            continue
        writer = written_by(message)
        if writer is None or writer == model_id:
            continue
        content = message.get("content")
        if not isinstance(content, list):
            continue
        kept = [block for block in content if not _is_redacted_reasoning(block)]
        if len(kept) < len(content):
            dropped += len(content) - len(kept)
            message["content"] = kept or [{"text": BLANK_TEXT}]
    return dropped


def _is_redacted_reasoning(block: Any) -> bool:
    reasoning = block.get("reasoningContent") if isinstance(block, dict) else None
    return isinstance(reasoning, dict) and "redactedContent" in reasoning


def _model_id(model: Any) -> str | None:
    """The model id of a Strands model, or None when its config names none."""
    model_id = model.get_config().get("model_id")
    return model_id if isinstance(model_id, str) and model_id else None


class DropForeignRedactedReasoning(Plugin):
    """Send each model only the encrypted reasoning it wrote itself.

    Encrypted reasoning (``reasoningContent.redactedContent``) can be read only by the model
    that wrote it. Amazon Ergo-1.0 puts such a block in every reply, and the history and
    AgentCore Memory keep it. A model change builds a new Agent from Memory
    (session_handle.py), and Strands 1.63 sends ``redactedContent`` to every model whose id
    names no DeepSeek model (``BedrockModel._rejects_reasoning_block``). On Bedrock
    (2026-12-14), after a session on Ergo, Claude Sonnet 4.6 rejected the request with
    "Invalid `data` in `redacted_thinking` block" and Kimi K3 with "encrypted reasoning was
    created for a different account or provider". The block stays in the history, so every
    later request of that session would fail the same way.

    Two handlers:

    - ``MessageAddedEvent``, ordered ``SDK_FIRST`` so it runs before the session manager
      stores the message: an assistant message that carries encrypted reasoning records
      the agent's model id as its writer (``metadata.custom[WRITER_KEY]``; Strands strips
      ``metadata`` before a model call, and Memory stores it with the message).
    - ``InvokeModelStage.Input``: in the copy of the messages Strands makes for this call,
      the encrypted reasoning that another model wrote is dropped
      (``drop_foreign_redacted_reasoning``). The history and Memory keep the blocks, so after
      a switch back the model is sent its own reasoning again.

    A session in which no model wrote encrypted reasoning is not changed at all: nothing
    is recorded and nothing is dropped. A switch between two Claude models also drops the
    first one's encrypted reasoning (rare: Claude encrypts a reasoning block only when its
    safety system flags it). Earlier turns' reasoning is optional context, while a request
    with a block the model cannot read fails on every turn after the switch.
    """

    name = "sdpm-drop-foreign-redacted-reasoning"

    def init_agent(self, agent: "Agent") -> None:
        """Register the writer record and the model-input handler on ``agent``."""
        agent.add_hook(self._on_message_added, MessageAddedEvent, order=HookOrder.SDK_FIRST)
        agent.add_middleware(InvokeModelStage.Input, self._on_model_input)

    def _on_message_added(self, event: MessageAddedEvent) -> None:
        message = event.message
        if message.get("role") != "assistant" or written_by(message) is not None:
            return
        content = message.get("content")
        if not isinstance(content, list) or not any(_is_redacted_reasoning(block) for block in content):
            return
        model_id = _model_id(event.agent.model)
        if model_id is None:
            return
        metadata = message.get("metadata")
        if not isinstance(metadata, dict):
            metadata = message["metadata"] = {}
        custom = metadata.get("custom")
        if not isinstance(custom, dict):
            custom = metadata["custom"] = {}
        custom[WRITER_KEY] = {"model_id": model_id}

    def _on_model_input(self, context: InvokeModelContext) -> InvokeModelContext:
        # context.messages is this call's copy, as for OmitImagesForTextOnlyModel.
        model_id = _model_id(context.model)
        if model_id is not None:
            drop_foreign_redacted_reasoning(context.messages, model_id)
        return context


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
