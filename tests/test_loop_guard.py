# SPDX-License-Identifier: MIT-0
from types import SimpleNamespace

from agent.resilience import LoopGuard


class _Agent:
    def __init__(self) -> None:
        self.cancelled = False

    def cancel(self) -> None:
        self.cancelled = True


def _event(stages: list[str]):
    return SimpleNamespace(
        tool_use={"name": "import_attachment", "input": {"source": "s", "deck_id": "d"}},
        result={"code": "IMPORT_INCOMPLETE", "completedStages": stages},
        agent=_Agent(),
    )


def test_loop_guard_resets_repeats_when_completed_stages_advance() -> None:
    guard = LoopGuard(max_tool_calls=20, fingerprint_repeat_limit=3)
    for stages in (["materialize"], ["materialize", "extract_text"], ["materialize", "extract_text", "extract_images"]):
        event = _event(stages)
        guard.after_tool(event)
        assert not event.agent.cancelled
        assert not guard.cancelled


def test_loop_guard_stops_three_no_progress_retries() -> None:
    guard = LoopGuard(max_tool_calls=20, fingerprint_repeat_limit=3)
    first = _event(["materialize"])
    guard.after_tool(first)
    second = _event(["materialize"])
    guard.after_tool(second)
    assert not guard.cancelled
    third = _event(["materialize"])
    guard.after_tool(third)
    assert guard.cancelled
    assert third.agent.cancelled


def _preview(image: bytes):
    return SimpleNamespace(
        tool_use={"name": "get_preview", "input": {"deck_id": "d", "slugs": ["cover"]}},
        result={"status": "success", "content": [{"text": "cover"},
                                                  {"image": {"format": "webp", "source": {"bytes": image}}}]},
        agent=_Agent(),
    )


def test_loop_guard_lets_the_same_call_with_a_new_result_through() -> None:
    guard = LoopGuard(max_tool_calls=20, fingerprint_repeat_limit=3)
    for image in (b"before", b"after-edit", b"after-second-edit"):
        guard.after_tool(_preview(image))
    assert not guard.cancelled


def test_loop_guard_stops_the_same_call_with_the_same_result_at_the_limit() -> None:
    guard = LoopGuard(max_tool_calls=20, fingerprint_repeat_limit=3)
    guard.after_tool(_preview(b"same"))
    guard.after_tool(_preview(b"same"))
    assert not guard.cancelled
    third = _preview(b"same")
    guard.after_tool(third)
    assert guard.cancelled and third.agent.cancelled
    assert guard.cancel_reason.endswith("repeated 3x")
