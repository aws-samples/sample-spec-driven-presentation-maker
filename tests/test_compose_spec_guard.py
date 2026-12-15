# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""Tests for compose_slides specification validation guard."""

from __future__ import annotations

import asyncio
import importlib.util
import json
import sys
import threading

import pytest
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import MagicMock


def _stub_module(monkeypatch, name: str, **attributes) -> ModuleType:
    module = ModuleType(name)
    for key, value in attributes.items():
        setattr(module, key, value)
    monkeypatch.setitem(sys.modules, name, module)
    return module


def _load_composer(monkeypatch):
    def tool_decorator(**_kwargs):
        return lambda function: function

    strands = _stub_module(monkeypatch, "strands", Agent=object, tool=tool_decorator)
    strands.__path__ = []
    _stub_module(
        monkeypatch,
        "strands.hooks.events",
        AfterInvocationEvent=type("AfterInvocationEvent", (), {}),
        AfterToolCallEvent=type("AfterToolCallEvent", (), {}),
        BeforeToolCallEvent=type("BeforeToolCallEvent", (), {}),
    )
    _stub_module(monkeypatch, "strands.hooks").__path__ = []
    _stub_module(monkeypatch, "strands.types.tools", ToolContext=object)
    _stub_module(monkeypatch, "strands.types").__path__ = []
    _stub_module(monkeypatch, "composition", resolve_parts=lambda *_args, **_kwargs: ("", []))
    _stub_module(
        monkeypatch,
        "cost_logger",
        log_slides_composed=lambda **_kwargs: None,
        log_usage=lambda **_kwargs: None,
    )
    _stub_module(monkeypatch, "message_hooks", LiftToolResultImages=object, DiscardThinkingOnlyMaxTokens=object, NudgeAfterMaxTokens=object)
    _stub_module(monkeypatch, "modes", MODES={})
    _stub_module(
        monkeypatch,
        "resilience",
        call_tool_with_retry=lambda client, stop=None, **kwargs: client.call_tool_sync(**kwargs),
        gate_tool_call=lambda _event: None,
        TURN_STOP_KEY="turn_stop",
        WorkStopped=type("WorkStopped", (RuntimeError,), {}),
    )

    root = Path(__file__).resolve().parents[1]
    spec = importlib.util.spec_from_file_location(
        "composer_spec_guard_under_test",
        root / "agent" / "modes" / "composer.py",
    )
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def _tool_context(tool_use_id: str) -> SimpleNamespace:
    return SimpleNamespace(
        tool_use={"toolUseId": tool_use_id}, invocation_state={}, cancel_signal=threading.Event(),
    )


def test_compose_slides_rejects_invalid_specs_before_dispatch(monkeypatch) -> None:
    composer = _load_composer(monkeypatch)
    client = MagicMock()
    client.call_tool_sync.return_value = {
        "status": "success",
        "content": [
            {
                "text": json.dumps(
                    {
                        "ok": False,
                        "errors": ["deck.json template is empty"],
                        "warnings": ["outline.md contains [TBD]"],
                        "slugs": ["intro", "detail"],
                    }
                )
            }
        ],
    }
    compose_slides = composer.make_compose_slides([client], model=object())
    tool_context = _tool_context("parent-1")

    async def collect() -> list:
        return [
            item
            async for item in compose_slides(
                deck_id="deck-1",
                slide_groups=[
                    {"slugs": ["intro"], "instruction": "Recurring elements pass."},
                    {"slugs": ["detail"], "instruction": "Compose content."},
                ],
                tool_context=tool_context,
            )
        ]

    outputs = asyncio.run(collect())

    assert len(outputs) == 1
    assert json.loads(outputs[0]) == {
        "status": "error",
        "errors": ["deck.json template is empty"],
        "warnings": ["outline.md contains [TBD]"],
        "instruction": (
            "Cannot compose: fix the listed spec problems, then call compose_slides again."
        ),
    }
    client.call_tool_sync.assert_called_once()
    call = client.call_tool_sync.call_args.kwargs
    assert call["name"] == "check_specs"
    assert call["arguments"] == {
        "deck_id": "deck-1",
        "assigned_slugs": ["intro", "detail"],
    }


class _ContractClient:
    """Dispatches call_tool_sync to the real sdpm.tools contract."""

    def call_tool_sync(self, tool_use_id: str, name: str, arguments: dict):
        del tool_use_id
        from sdpm import tools as contract

        result = getattr(contract, name)(**arguments)
        return {"status": "success", "content": [{"text": json.dumps(result, ensure_ascii=False)}]}


def _deck_with_specs(tmp_path: Path) -> str:
    from sdpm import tools as contract

    deck_dir = contract.init_deck_workspace("deck")["output_dir"]
    contract.apply_style(deck_dir, style="typographic", template="blank-dark")
    (Path(deck_dir) / "specs" / "brief.md").write_text("# Brief\n", encoding="utf-8")
    (Path(deck_dir) / "specs" / "outline.md").write_text(
        "# D\n\n## S\n- [a] A\n  - body: b\n  - visual: v\n  - evidence: e\n", encoding="utf-8",
    )
    return deck_dir


def test_composer_opening_replays_start_composing(monkeypatch, tmp_path: Path) -> None:
    """compose_slides seeds each composer's history with its own start_composing call."""
    composer = _load_composer(monkeypatch)
    deck_dir = _deck_with_specs(tmp_path)

    deck = composer._start_composing(_ContractClient(), deck_dir, ["a"])
    assert deck["specs_ok"] is True and deck["assigned_slugs"] == ["a"]

    replay = composer._replay_start_composing(deck_dir, ["a"], deck)
    assert [m["role"] for m in replay] == ["assistant", "user"]
    tool_use = replay[0]["content"][1]["toolUse"]
    assert tool_use["name"] == "start_composing"
    assert tool_use["input"] == {"deck_id": deck_dir, "assigned_slugs": ["a"]}
    result = replay[1]["content"][0]["toolResult"]
    assert result["toolUseId"] == tool_use["toolUseId"]
    assert json.loads(result["content"][0]["text"])["deck"]["outline"].startswith("# D")


def test_composer_start_rejects_broken_specs(monkeypatch, tmp_path: Path) -> None:
    composer = _load_composer(monkeypatch)
    from sdpm import tools as contract

    deck_dir = contract.init_deck_workspace("deck")["output_dir"]
    with pytest.raises(RuntimeError, match="specs rejected"):
        composer._start_composing(_ContractClient(), deck_dir, ["a"])


def _dispatch(monkeypatch, output_format: str | None) -> tuple[MagicMock, list, list]:
    """Run compose_slides with a fake MCP client; returns (client, resolved mode parts, outputs)."""
    composer = _load_composer(monkeypatch)
    resolved: list = []
    monkeypatch.setattr(composer, "resolve_parts", lambda parts, **_kw: resolved.append(parts) or ("", []))
    _stub_module(monkeypatch, "model_profiles", MODEL_PROFILES={})
    monkeypatch.setattr(composer, "MODES", {
        "composer": SimpleNamespace(parts=["pptx-parts"]),
        "html_composer": SimpleNamespace(parts=["html-parts"]),
    })
    spec = {"ok": True, "errors": [], "warnings": [], "slugs": ["a"]}
    if output_format:
        spec["outputFormat"] = output_format

    def call_tool_sync(tool_use_id, name, arguments):
        del tool_use_id
        if name == "check_specs":
            return {"status": "success", "content": [{"text": json.dumps(spec)}]}
        if name == "start_composing":
            return {"status": "success", "content": [{"text": json.dumps({"deck": {"specs_ok": True}})}]}
        return {"status": "success", "content": [{"text": "{}"}]}

    client = MagicMock()
    client.call_tool_sync.side_effect = call_tool_sync
    compose_slides = composer.make_compose_slides([client], model=object())

    async def collect() -> list:
        return [
            item
            async for item in compose_slides(
                deck_id="deck-1",
                slide_groups=[{"slugs": ["a"], "instruction": "Recurring elements pass."}],
                tool_context=_tool_context("parent-html"),
            )
        ]

    return client, resolved, asyncio.run(collect())


def _calls(client: MagicMock, name: str) -> list[dict]:
    return [c.kwargs["arguments"] for c in client.call_tool_sync.call_args_list if c.kwargs["name"] == name]


def test_compose_slides_dispatches_html_composer_for_html_decks(monkeypatch) -> None:
    client, resolved, outputs = _dispatch(monkeypatch, "html")
    assert resolved == [["html-parts"]]
    assert _calls(client, "start_composing") == [{"deck_id": "deck-1", "assigned_slugs": ["a"], "mode": "html"}]
    building = [o for o in outputs if isinstance(o, dict) and o.get("status") == "building"]
    assert building == [{"status": "building", "message": "Building the HTML deck..."}]


@pytest.mark.parametrize("output_format", [None, "pptx"])
def test_compose_slides_pptx_arguments_unchanged(monkeypatch, output_format) -> None:
    client, resolved, outputs = _dispatch(monkeypatch, output_format)
    assert resolved == [["pptx-parts"]]
    assert _calls(client, "start_composing") == [{"deck_id": "deck-1", "assigned_slugs": ["a"]}]
    building = [o for o in outputs if isinstance(o, dict) and o.get("status") == "building"]
    assert building == [{"status": "building", "message": "Building final PPTX..."}]


def test_html_replay_carries_mode(monkeypatch) -> None:
    composer = _load_composer(monkeypatch)
    replay = composer._replay_start_composing("deck-1", ["a"], {"specs_ok": True}, "html")
    assert replay[0]["content"][1]["toolUse"]["input"] == {"deck_id": "deck-1", "assigned_slugs": ["a"], "mode": "html"}
    pptx = composer._replay_start_composing("deck-1", ["a"], {"specs_ok": True})
    assert pptx[0]["content"][1]["toolUse"]["input"] == {"deck_id": "deck-1", "assigned_slugs": ["a"]}


def test_composer_no_longer_prefetches_by_hand() -> None:
    src = (Path(__file__).resolve().parents[1] / "agent" / "modes" / "composer.py").read_text(encoding="utf-8")
    assert "_prefetch_deck_specs" not in src
    assert "read_workflows" not in src
    assert "analyze_template" not in src  # comes back inside start_composing's payload
