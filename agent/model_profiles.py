# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""Per-model Bedrock invocation profiles.

Centralises the differences in how each Bedrock model must be called
(e.g. Opus 4.7 rejects `temperature` because of extended thinking,
while Sonnet accepts `temperature=0.1`).

Structure inspired by aws-samples/generative-ai-use-cases's
`packages/cdk/lambda/utils/models.ts` (family-default constants + model-id map).

Usage:
    from model_profiles import build_model_kwargs
    model = BedrockModel(**build_model_kwargs("global.anthropic.claude-opus-4-7"))
"""

from dataclasses import dataclass, replace
from typing import Literal

from strands.models.bedrock import CacheConfig

# Bedrock beta value that lets a request set thinking.block_binding (Claude 5.5 and later).
THINKING_BINDING_BETA = "thinking-binding-controls-2026-08-01"


@dataclass(frozen=True)
class ModelProfile:
    """Bedrock invocation parameters for one model family.

    Attributes:
        temperature: Sampling temperature. ``None`` means "do not pass
            ``temperature`` to BedrockModel at all" — required for models
            that reject the parameter (e.g. Claude Opus 4.7 extended thinking).
        cache_strategy: Prompt-caching strategy. ``"auto"`` enables
            Strands' automatic prompt cache. ``"none"`` disables it for
            models that do not support prompt caching on Bedrock.
            ``"system"`` keeps Strands' automatic cache off and only puts the
            system prompt's own cache point in (see ``caches_system_prompt``),
            for a model that accepts Bedrock's ``cachePoint`` while Strands'
            model data lists no prompt caching for it.
        compose_capable: Whether the model has sufficient capability for
            slide generation (compose). Models below Sonnet-class should
            set this to ``False``.
        max_tokens: Maximum output tokens per response. Without an explicit
            value Bedrock applies a small model default, which truncates
            long single-call outputs (e.g. writing specs/brief.md in one
            run_python call) and surfaces as MaxTokensReachedException.
        text_only: Whether the model reads text only. When ``True`` the agent
            shows the model a short text note in place of every image block
            (``message_hooks.OmitImagesForTextOnlyModel``), so an image from a
            tool or a user does not fail the request. Not a Bedrock parameter:
            ``to_bedrock_kwargs`` leaves it out. Only the session's agent reads
            it (``factory.assemble_agent``); composers do not, so a text-only
            model must also be ``compose_capable=False``.
        drop_stale_thinking: Whether requests set
            ``thinking.block_binding.prefix_mismatch_behavior="drop_block"`` (with its beta
            value), so a replayed thinking block whose earlier content changed is dropped by
            Bedrock instead of failing the request. For models that bind thinking blocks to
            the conversation and reject a mismatch by default (Opus 5.6, Sonnet 5.6).
    """

    temperature: float | None = 0.1
    cache_strategy: Literal["auto", "system", "none"] = "auto"
    compose_capable: bool = True
    max_tokens: int | None = 32768
    text_only: bool = False
    drop_stale_thinking: bool = False

    @property
    def caches_system_prompt(self) -> bool:
        """Whether the system prompt gets a ``cachePoint`` before its per-turn part.

        ``resolve_parts(enable_cache=...)`` places it for the session's agent
        (``factory.refresh_prompt``), and ``compose_slides`` for its composers.
        True for ``"auto"`` and ``"system"``.
        """
        return self.cache_strategy in ("auto", "system")

    def with_overrides(self, **kwargs) -> "ModelProfile":
        """Return a new profile with the given fields overridden.

        Reserved for future per-usecase tuning (e.g. main vs sub
        agent wanting different temperature on the same model).
        """
        return replace(self, **kwargs)

    def to_bedrock_kwargs(self) -> dict:
        """Convert the profile to kwargs for ``BedrockModel(**kwargs)``."""
        kwargs: dict = {}
        if self.temperature is not None:
            kwargs["temperature"] = self.temperature
        if self.cache_strategy == "auto":
            kwargs["cache_config"] = CacheConfig(strategy="auto")
        if self.max_tokens is not None:
            kwargs["max_tokens"] = self.max_tokens
        if self.drop_stale_thinking:
            kwargs["additional_request_fields"] = {
                "anthropic_beta": [THINKING_BINDING_BETA],
                "thinking": {"type": "adaptive", "block_binding": {"prefix_mismatch_behavior": "drop_block"}},
            }
        return kwargs


# ---------------------------------------------------------------------------
# Family defaults
# ---------------------------------------------------------------------------

# Claude (Anthropic) — standard models accept temperature and support prompt caching.
CLAUDE_STANDARD = ModelProfile(temperature=0.1, cache_strategy="auto")

# Claude Haiku — same invocation params as standard, but not capable enough for compose.
CLAUDE_HAIKU = ModelProfile(temperature=0.1, cache_strategy="auto", compose_capable=False)

# Claude with extended thinking (e.g. Opus 4.7, 4.8, 5.5, 5.6, Sonnet 5.5, 5.6). Bedrock
# rejects ``temperature`` because extended thinking forces temperature=1
# internally; passing it triggers ``ValidationException: temperature is
# deprecated``.
# Opus 5.5 verified in ap-northeast-1 on 2026-09-23: temperature=0.1 rejected
# with that message, temperature omitted accepted, cachePoint accepted.
# Sonnet 5.5 verified in ap-northeast-1 on 2026-09-29: same behaviour
# (temperature=1.0 is also accepted, but omitting it is the safe form);
# cachePoint wrote then read a 10,803-token system prefix.
# Haiku 5.5 verified in ap-northeast-1 on 2026-10-08: same behaviour
# (0.1 rejected, 1.0 and omitted accepted); cachePoint wrote then read an
# 8,003-token system prefix. Unlike Haiku 4.5 it is compose_capable: a
# feasibility check on the deployed stack (2026-10-08) judged its decks
# usable, so it is also listed in the Recommended group.
# Opus 5.6 and Sonnet 5.6 verified in ap-northeast-1 on 2026-12-22: 0.1 rejected
# (the message is now "The provided request is not valid"), 1.0 and omitted
# accepted; cachePoint wrote then read a 22,503-token system prefix on both.
CLAUDE_EXTENDED_THINKING = ModelProfile(temperature=None, cache_strategy="auto")

# Claude whose thinking is always on and bound to the conversation (Opus 5.6, Sonnet 5.6).
# Each replayed thinking block must follow the same system prompt, tools and earlier messages
# it was written after; otherwise the request fails with a 400, which Converse reports as
# "The provided request is not valid" (Opus 5.5 / Sonnet 5.5 let it through on accounts that
# used Claude on Bedrock before 2026-08-31). drop_block makes Bedrock drop such a block and
# every later one instead. The agent keeps its system prompt the same for the whole
# conversation (the time goes with each turn's input, session_runtime.turn_input), so this
# is the safety net for a history restored from Memory or edited by a hook, and for a block
# that Strands 1.63 folded from two thinking blocks streamed under one ConverseStream content
# block index (one reasoningText carrying both signatures; rejected the same way).
# https://docs.aws.amazon.com/bedrock/latest/userguide/claude-messages-thinking-block-binding.html
CLAUDE_BOUND_THINKING = ModelProfile(temperature=None, cache_strategy="auto", drop_stale_thinking=True)

# Claude with adaptive thinking (e.g. Opus 4.6). Temperature=1 is required
# when reasoning is enabled; Strands handles this internally.
CLAUDE_ADAPTIVE_THINKING = ModelProfile(temperature=1.0, cache_strategy="auto")

# Third-party models that reject Bedrock's inference knobs on Converse.
# Named after the constraint rather than a vendor because two unrelated
# providers share it exactly: OpenAI GPT (gpt-6-astra/sol/luna, gpt-6.1-sol,
# gpt-5.6-terra)
# and Moonshot AI (kimi-k3).
#
# temperature MUST be None — these models reject `temperature` on
# Converse/ConverseStream with
# "ValidationException: This model doesn't support the temperature field."
# (`topP` is rejected the same way, but to_bedrock_kwargs never emits it.)
# For GPT this differs from the removed bedrock-mantle path, which accepted
# temperature via the OpenAI Responses API — so 0.7 looked fine until the
# migration to Converse.
#
# cache_strategy must stay "none": Bedrock-native cachePoint (what Strands'
# CacheConfig emits) is rejected for these models with AccessDeniedException.
# They still benefit from caching — model-native *implicit* prompt caching is
# on by default and needs no request parameter. Verified with a 1,992-token
# system prefix (GPT) and an 813-token one (Kimi K3): reported as
# cacheWriteInputTokens, then cacheReadInputTokens on subsequent calls.
# Do not "fix" this to "auto".
#
# max_tokens must stay generous. Kimi K3 always emits reasoningContent, and
# those tokens count against the output budget: at maxTokens=16 a one-word
# answer returned 12 reasoning deltas, zero text and stopReason=max_tokens.
#
# Verified in ap-northeast-1: GPT Astra/Terra 2026-09-10, Kimi K3 2026-09-19,
# GPT-6 Sol/Luna 2026-09-23 (temperature rejected at any value; cachePoint
# rejected with AccessDeniedException), GPT-6.1 Sol 2026-09-30 (same; the launch
# announcement's "explicit prompt caching" does not reach Converse — cachePoint
# was rejected in ap-northeast-1 and us-east-1 with a 10k-token prefix, while
# implicit caching wrote then read a 2,015-token system prefix).
NO_TEMPERATURE_IMPLICIT_CACHE = ModelProfile(temperature=None, cache_strategy="none")

# Models that reject `temperature` and read text only: Amazon Ergo-1.0. Named after
# the constraints rather than the vendor, like NO_TEMPERATURE_IMPLICIT_CACHE.
#
# temperature MUST be None: Converse rejects 0.1 and 1.0 with "ValidationException:
# This model doesn't support the temperature field. Remove temperature and try again."
# A request without it, and without any effort field in additionalModelRequestFields,
# is accepted.
#
# cache_strategy="system": unlike GPT and Kimi K3, this model accepts Bedrock's
# cachePoint, and it needs one before the per-user part at the end of the system prompt
# (the environment; the time is no longer in the system prompt, it goes with each turn's
# input). With a ~4,900-token system prompt whose last line changed between two turns, the
# second turn read nothing from the cache as one text block, and read 4,870 tokens with a
# cachePoint before the changing line. Within a turn
# (the same system prompt, the messages growing), implicit caching read the whole previous
# request either way, cachePoint or not. "auto" would place that cachePoint too, but
# Strands 1.63 has no prompt-caching data for this model id, so it would add no cache
# point of its own and would log a warning on every request.
#
# text_only=True: an image block is rejected, in a user message and inside a
# toolResult, with "ValidationException: This model doesn't support the image content
# block that you provided. Update the content block and try again." The note
# OmitImagesForTextOnlyModel sends in its place, next to a toolResult, is accepted.
# compose_capable=False: the composer checks its slides by looking at previews.
#
# max_tokens must stay generous: the model always reasons (an opaque redactedContent
# block before the answer), and those tokens count against the output budget. At
# maxTokens=16 a one-word answer returned reasoning only and stopReason=max_tokens; a
# request for 400 words used all 4,096 output tokens with about 2,500 characters of text.
# A tool round trip worked with the reasoning block sent back the way Strands sends it.
#
# Verified in us-west-2 (global inference profile) on 2026-12-14.
NO_TEMPERATURE_TEXT_ONLY = ModelProfile(
    temperature=None, cache_strategy="system", compose_capable=False, text_only=True,
)


# Fallback profile when a model id is not explicitly registered.
_DEFAULT = CLAUDE_STANDARD


# ---------------------------------------------------------------------------
# Model id → profile map
# ---------------------------------------------------------------------------
# Keep in sync with:
#   - infra/lib/model-metadata.ts (UI display)
#   - infra/config.yaml#model.allowedModelIds (runtime selection)

MODEL_PROFILES: dict[str, ModelProfile] = {
    # Anthropic Claude
    "global.anthropic.claude-opus-5-6": CLAUDE_BOUND_THINKING,
    "global.anthropic.claude-sonnet-5-6": CLAUDE_BOUND_THINKING,
    "global.anthropic.claude-opus-5-5": CLAUDE_EXTENDED_THINKING,
    "global.anthropic.claude-sonnet-5-5": CLAUDE_EXTENDED_THINKING,
    "global.anthropic.claude-sonnet-5": CLAUDE_ADAPTIVE_THINKING,
    "global.anthropic.claude-opus-4-8": CLAUDE_EXTENDED_THINKING,
    "global.anthropic.claude-opus-4-7": CLAUDE_EXTENDED_THINKING,
    "global.anthropic.claude-opus-4-6-v1": CLAUDE_ADAPTIVE_THINKING,
    "global.anthropic.claude-sonnet-4-6": CLAUDE_STANDARD,
    "global.anthropic.claude-haiku-5-5": CLAUDE_EXTENDED_THINKING,
    "global.anthropic.claude-haiku-4-5-20251001-v1:0": CLAUDE_HAIKU,
    # OpenAI GPT (Converse API via global inference profile)
    "global.openai.gpt-6-astra": NO_TEMPERATURE_IMPLICIT_CACHE,
    "global.openai.gpt-6.1-sol": NO_TEMPERATURE_IMPLICIT_CACHE,
    "global.openai.gpt-6-sol": NO_TEMPERATURE_IMPLICIT_CACHE,
    "global.openai.gpt-6-luna": NO_TEMPERATURE_IMPLICIT_CACHE,
    "global.openai.gpt-5.6-terra": NO_TEMPERATURE_IMPLICIT_CACHE,
    # Moonshot AI (Converse API via global inference profile)
    "global.moonshotai.kimi-k3": NO_TEMPERATURE_IMPLICIT_CACHE,
    # Amazon (Converse API via global inference profile; chat only, text only)
    "global.amazon.ergo-1.0": NO_TEMPERATURE_TEXT_ONLY,
}


def build_model_kwargs(model_id: str, **overrides) -> dict:
    """Build BedrockModel kwargs for ``model_id``.

    Args:
        model_id: Bedrock inference profile id.
        **overrides: Optional per-call overrides applied on top of the
            family profile (e.g. ``temperature=0.0`` for a specific
            deterministic usecase).

    Returns:
        A dict suitable for ``BedrockModel(**kwargs)``. Always contains
        ``model_id``; may omit ``temperature`` for models whose profile
        has ``temperature=None``.
    """
    profile = MODEL_PROFILES.get(model_id, _DEFAULT)
    if overrides:
        profile = profile.with_overrides(**overrides)
    return {"model_id": model_id, **profile.to_bedrock_kwargs()}
