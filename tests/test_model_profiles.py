# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""Tests for agent/model_profiles.py and the model registry around it.

A Bedrock model is registered in three places (.kiro/steering/principles.md, "Adding a New
Bedrock Model"): its invocation profile in agent/model_profiles.py, its picker entry in
infra/lib/model-metadata.ts, and model.allowedModelIds in infra/config.example.yaml.
"""

import re
from pathlib import Path
from types import ModuleType

from agent_modules import load

ROOT = Path(__file__).resolve().parents[1]
ERGO = "global.amazon.ergo-1.0"


def _metadata_regex() -> re.Pattern[str]:
    """The regex infra/lib/resolve-model-env.js reads model-metadata.ts with when the Web UI
    is built (buildspec.yml), read out of that file. It needs displayName, then description,
    then composable, in one object with no nested braces; in any other order the build
    loses `composable: false`. The pattern is valid in both JavaScript and Python."""
    source = (ROOT / "infra" / "lib" / "resolve-model-env.js").read_text(encoding="utf-8")
    found = re.search(r"^const re = /(.+)/g;$", source, re.MULTILINE)
    assert found, "the metadata regex was not found in infra/lib/resolve-model-env.js"
    return re.compile(found.group(1))


def _profiles() -> ModuleType:
    return load("model_profiles")


def _metadata_as_the_web_ui_build_reads_it() -> dict[str, dict]:
    source = (ROOT / "infra" / "lib" / "model-metadata.ts").read_text(encoding="utf-8")
    return {
        m.group(1): {"displayName": m.group(2), "description": m.group(3), "composable": m.group(4) != "false"}
        for m in _metadata_regex().finditer(source)
    }


def _example_config_list(key: str) -> list[str]:
    """The quoted IDs of one list under ``model:`` in infra/config.example.yaml."""
    text = (ROOT / "infra" / "config.example.yaml").read_text(encoding="utf-8")
    block = re.search(rf"^  {key}:\n((?:    - .*\n)+)", text, re.MULTILINE)
    assert block, f"model.{key} not found in infra/config.example.yaml"
    return re.findall(r'^    - "([^"]+)"', block.group(1), re.MULTILINE)


def test_ergo_kwargs_follow_its_profile() -> None:
    # temperature=None, and cache_strategy="system" leaves Strands' cache_config out:
    # neither key reaches BedrockModel.
    assert _profiles().build_model_kwargs(ERGO) == {"model_id": ERGO, "max_tokens": 32768}


def test_ergo_caches_only_its_system_prompt() -> None:
    # The system prompt's cachePoint before the environment (resolve_parts), without Strands'
    # cache_config, whose "auto" would warn on every request for this model id.
    profile = _profiles().MODEL_PROFILES[ERGO]
    assert profile.caches_system_prompt is True
    assert "cache_config" not in profile.to_bedrock_kwargs()


def test_the_system_cache_point_is_unchanged_for_every_other_model() -> None:
    profiles = _profiles()
    for model_id, profile in profiles.MODEL_PROFILES.items():
        if model_id != ERGO:
            assert profile.caches_system_prompt is (profile.cache_strategy == "auto"), model_id
            assert ("cache_config" in profile.to_bedrock_kwargs()) is profile.caches_system_prompt, model_id


def test_ergo_is_chat_only_and_text_only() -> None:
    profile = _profiles().MODEL_PROFILES[ERGO]
    assert profile.compose_capable is False
    assert profile.text_only is True


def test_every_other_model_reads_images() -> None:
    profiles = _profiles().MODEL_PROFILES
    assert [model_id for model_id, profile in profiles.items() if profile.text_only] == [ERGO]


def test_text_only_is_not_a_bedrock_parameter() -> None:
    profile = _profiles().MODEL_PROFILES[ERGO]
    assert profile.to_bedrock_kwargs() == profile.with_overrides(text_only=False).to_bedrock_kwargs()


def test_ergo_is_registered_in_all_three_places() -> None:
    assert ERGO in _profiles().MODEL_PROFILES
    metadata = _metadata_as_the_web_ui_build_reads_it()
    assert metadata[ERGO]["displayName"] and metadata[ERGO]["description"]
    assert metadata[ERGO]["composable"] is False, "the Create picker must not offer a chat-only model"
    assert ERGO in _example_config_list("allowedModelIds")
    assert ERGO not in _example_config_list("recommendedModelIds")


OPUS_56 = "global.anthropic.claude-opus-5-6"
SONNET_56 = "global.anthropic.claude-sonnet-5-6"


def test_opus_and_sonnet_5_6_drop_stale_thinking_blocks() -> None:
    """#926: these two bind each replayed thinking block to what came before it and fail the
    request on a mismatch; drop_block (with its beta value) makes Bedrock drop the block."""
    profiles = _profiles()
    for model_id in (OPUS_56, SONNET_56):
        kwargs = profiles.build_model_kwargs(model_id)
        assert kwargs["additional_request_fields"] == {
            "anthropic_beta": ["thinking-binding-controls-2026-08-01"],
            "thinking": {"type": "adaptive", "block_binding": {"prefix_mismatch_behavior": "drop_block"}},
        }, model_id
        assert "temperature" not in kwargs and "cache_config" in kwargs, model_id


def test_only_the_bound_thinking_models_send_additional_request_fields() -> None:
    profiles = _profiles()
    for model_id in profiles.MODEL_PROFILES:
        sends = "additional_request_fields" in profiles.build_model_kwargs(model_id)
        assert sends is (model_id in (OPUS_56, SONNET_56)), model_id
