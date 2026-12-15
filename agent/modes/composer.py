# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""Composer agent: compose_slides tool with parallel execution, prefetch, and post-build."""

import asyncio
import contextlib
import json
import logging
import os
import queue
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor

from strands import Agent, tool as strands_tool
from strands.hooks.events import AfterInvocationEvent, AfterToolCallEvent, BeforeToolCallEvent
from strands.tools.executors import SequentialToolExecutor
from strands.types.tools import ToolContext

from compose_messaging import COMPOSER_MESSAGE_PREFIX, make_report_tool
from composition import resolve_parts
from cost_logger import log_slides_composed, log_usage
from message_hooks import DiscardThinkingOnlyMaxTokens, LiftToolResultImages, NudgeAfterMaxTokens
from modes import MODES  # imported lazily in compose_slides if needed
from resilience import TURN_STOP_KEY, WorkStopped, call_tool_with_retry, gate_tool_call
from shared.compose_groups import repeated_slug_error
from steer_inbox import SteerInbox

logger = logging.getLogger("sdpm.agent")


# Stop a composer that is stuck in a failure loop. After this many consecutive
# tool errors, the next tool call is cancelled and the LLM is told to stop and
# summarize instead of retrying further.
ERROR_LIMIT = 5
ERROR_LIMIT_PROMPT = (
    "Tool calls have failed 5 times in a row. "
    "Further attempts are unlikely to succeed — stop calling tools. "
    "Respond with a plain-text summary: which slides were completed, "
    "which failed, and the last error you saw."
)


class GuardStopped(RuntimeError):
    """A composer was cancelled by its LoopGuard; compose_slides reports its group as failed."""


CANCELLED_NOTICE = (
    "Stopped: the turn was cancelled, and the deck was not built. "
    "generated_slides lists the groups that finished; slides of the other "
    "groups may be missing or incomplete. Do not call compose_slides again "
    "unless the user asks."
)


def _start_composing_args(deck_id: str, assigned_slugs: list[str], mode: str | None) -> dict:
    """start_composing arguments; ``mode`` is sent only for HTML decks (PPTX calls stay as before)."""
    arguments: dict = {"deck_id": deck_id, "assigned_slugs": assigned_slugs}
    if mode == "html":
        arguments["mode"] = "html"
    return arguments


def _start_composing(mcp_client, deck_id: str, assigned_slugs: list[str], mode: str | None = None) -> dict:
    """Call the composer's entry tool and return its ``deck`` part.

    The same call an interactive composer makes first; here it is made on the
    composer's behalf and replayed into its history as a tool result, so the
    composer starts with its inputs already in hand (see sdpm.entry).
    """
    result = call_tool_with_retry(
        mcp_client,
        tool_use_id=f"prefetch-{uuid.uuid4().hex[:8]}",
        name="start_composing",
        arguments=_start_composing_args(deck_id, assigned_slugs, mode),
    )
    if result.get("status") == "error":
        raise RuntimeError(f"start_composing failed for deck {deck_id}: {result.get('content')}")
    for item in result.get("content", []):
        if isinstance(item, dict) and "text" in item:
            payload = json.loads(item["text"])
            if not payload.get("specs_ok", payload.get("deck", {}).get("specs_ok")):
                raise RuntimeError(
                    f"specs rejected for deck {deck_id}: {'; '.join(payload.get('errors') or [])}"
                )
            return payload["deck"]
    raise RuntimeError(f"start_composing returned no payload for deck {deck_id}")


def _replay_start_composing(
    deck_id: str, assigned_slugs: list[str], deck: dict, mode: str | None = None,
) -> list[dict]:
    """assistant toolUse + user toolResult pair for a start_composing call already made."""
    tool_use_id = f"prefill-{uuid.uuid4().hex[:8]}"
    return [
        {
            "role": "assistant",
            "content": [
                {"text": "I'll start by loading my assignment."},
                {"toolUse": {
                    "toolUseId": tool_use_id,
                    "name": "start_composing",
                    "input": _start_composing_args(deck_id, assigned_slugs, mode),
                }},
            ],
        },
        {
            "role": "user",
            "content": [{"toolResult": {
                "toolUseId": tool_use_id,
                "content": [{"text": json.dumps({"deck": deck}, ensure_ascii=False)}],
                "status": "success",
            }}],
        },
    ]


def make_compose_slides(mcp_servers: list, model, composer_mcp_factory=None, extra_tools=None, model_id: str = "", user_id: str = "", session_id: str = "", messaging=None):
    """Create compose_slides tool with closed-over MCP servers and model.

    Args:
        mcp_servers: List of MCPClient instances exposed as composer tools.
        model: BedrockModel instance.
        composer_mcp_factory: Optional callable returning a fresh MCPClient for
            prefetch/per-group isolation. Accepts the Mcp-Session-Id to use, so
            each group gets its own microVM while keeping that id stable across
            composes. If None, falls back to mcp_servers[0]
            (legacy shared-client behavior).
        extra_tools: Optional list of additional tools (e.g. web_fetch) to give composers.
        user_id: Cognito user ID, propagated to composer trace attributes and
            usage logs for per-user measurement.
        session_id: Runtime session ID, propagated alongside user_id.
        messaging: Optional compose_messaging.ComposeMessaging. Each composer then gets an
            inbox the orchestrator's message_composer reaches, and a
            report_to_orchestrator tool.
    """
    _extra_tools = extra_tools or []
    mcp_client = mcp_servers[0] if mcp_servers else None
    max_concurrency = int(os.environ.get("COMPOSER_MAX_CONCURRENCY", "10"))

    @strands_tool(
        name="compose_slides",
        context=True,
        description=(
            "Dispatch composer agents for the groups given — one independent composer "
            "per group, writing each slide's file (slides/<slug>.json, or .html in an "
            "HTML deck). Runs only what you pass: the recurring "
            "elements pass and the content pass are separate calls. "
            f"Up to {max_concurrency} groups run concurrently. "
            "Use this once outline.md is finalized.\n\n"
            "It runs in the background: the call returns at once, and its report is "
            "delivered to you automatically when the composers finish. Until the report "
            "arrives the composers are still writing the slides, so after dispatching, "
            "tell the user in a sentence what is being composed and end your turn (or do "
            "other work the user asked for that does not need these slides). You are woken "
            "with the report; that is the time to look at the slides with get_preview. "
            "While it runs, message_composer reaches a running composer.\n\n"
            "The composer reads specs/ (brief, outline, art-direction) for all content "
            "and design decisions. The instruction only needs to specify which slides "
            "to compose. Add user requests or review feedback if applicable, but do NOT "
            "invent layout or design directives — the composer makes those decisions."
        ),
        inputSchema={
            "json": {
                "type": "object",
                "properties": {
                    "deck_id": {
                        "type": "string",
                        "description": "Deck ID for the presentation workspace (e.g. 'abc12345').",
                    },
                    "slide_groups": {
                        "type": "array",
                        "description": (
                            "Groups of slides to compose in parallel. Each group becomes "
                            "one composer agent."
                        ),
                        "items": {
                            "type": "object",
                            "properties": {
                                "slugs": {
                                    "type": "array",
                                    "items": {"type": "string"},
                                    "description": (
                                        "Slugs of slides this group's composer will write. "
                                        "Must match slugs declared in outline.md. "
                                        "Example: ['intro', 'agenda']."
                                    ),
                                    "minItems": 1,
                                },
                                "instruction": {
                                    "type": "string",
                                    "description": (
                                        "Instruction for the composer. Keep minimal:\n"
                                        "  • Recurring elements pass (first call, one group, all slugs): 'Recurring elements pass.'\n"
                                        "  • Content: 'Compose these slides following specs/'\n"
                                        "  • User requests: pass through the user's words as-is\n"
                                        "  • Review fixes: describe the problem, not the solution "
                                        "(e.g. 'slides X and Y lack visual consistency' not 'use timeline layout')\n"
                                        "Do NOT add layout, design, or style directives on your own — "
                                        "the composer has design expertise and reads art-direction.html."
                                    ),
                                },
                            },
                            "required": ["slugs", "instruction"],
                        },
                        "minItems": 1,
                    },
                },
                "required": ["deck_id", "slide_groups"],
            }
        },
    )
    async def compose_slides(deck_id: str, slide_groups: list, tool_context: ToolContext):
        """Compose slides by delegating to composer agents.

        Runs as a background task of the orchestrator (background.py): the call returns a
        dispatch notice at once, and Strands delivers the report into the history when
        this generator ends. Async generator: yields progress dicts, then the report str.

        Cancelled (a stop of the session's work, the task timeout, shutdown): sets the stop
        event first, so the composers and the pool below stop without being waited for.
        """
        # The session's stop event. Not tool_context.cancel_signal: Strands clears that one
        # when the parent invocation ends, and a cancelled compose returns without waiting
        # for its composers, so they would miss the cancel and run on (and write) alone.
        stop: threading.Event = tool_context.invocation_state.get(TURN_STOP_KEY, tool_context.cancel_signal)
        tool_use_id = tool_context.tool_use.get("toolUseId", "")
        async with contextlib.aclosing(_compose(deck_id, slide_groups, stop, tool_use_id)) as items:
            try:
                async for item in items:
                    yield item
            except (asyncio.CancelledError, GeneratorExit):
                stop.set()
                raise

    async def _compose(deck_id: str, slide_groups: list, stop: threading.Event, tool_use_id: str = ""):
        """compose_slides' work: loads the canonical composer workflow, injects deck-specific
        context and runs the groups in parallel."""
        # LLM sometimes passes slide_groups as a JSON string instead of a list
        if isinstance(slide_groups, str):
            slide_groups = json.loads(slide_groups)

        group_error = repeated_slug_error(slide_groups)
        if group_error:
            yield json.dumps({
                "status": "error",
                "errors": [group_error],
                "warnings": [],
                "instruction": "Cannot compose: list each slug in one group, once, then call compose_slides again.",
            })
            return

        # Validate the deck specification once before launching composers.
        spec_warnings: list[str] = []
        outline_slugs: list[str] = []
        html_deck = False
        if mcp_client:
            assigned_slugs = [slug for group in slide_groups for slug in group["slugs"]]
            # On a worker thread, as the two calls below: these are blocking MCP calls
            # (seconds, a retry backs off 2-3 s), and this generator runs on the session's
            # event loop, which a stop's cancel needs. Cancelled, the await ends at once;
            # the thread finishes its call alone and its result is dropped.
            try:
                check_result = await asyncio.to_thread(
                    call_tool_with_retry,
                    mcp_client,
                    tool_use_id=f"precheck-{uuid.uuid4().hex[:8]}",
                    name="check_specs",
                    arguments={"deck_id": deck_id, "assigned_slugs": assigned_slugs},
                    stop=stop,
                )
            except WorkStopped:
                # A Stop in the retry backoff can end the call before cancel_all runs:
                # the same cancelled report as a Stop that lands between the groups.
                yield json.dumps({
                    "status": "cancelled", "generated_slides": [], "failed_groups": [],
                    "partial": False, "summaries": {}, "notice": CANCELLED_NOTICE,
                })
                return
            spec_result: dict = {
                "ok": False,
                "errors": ["check_specs returned no validation result"],
                "warnings": [],
                "slugs": [],
            }
            for item in check_result.get("content", []):
                if isinstance(item, dict) and "text" in item:
                    try:
                        parsed = json.loads(item["text"])
                    except (json.JSONDecodeError, TypeError):
                        continue
                    if isinstance(parsed, dict):
                        spec_result = parsed
                        break

            spec_warnings = list(spec_result.get("warnings") or [])
            outline_slugs = list(spec_result.get("slugs") or [])
            html_deck = (spec_result.get("outputFormat") or "pptx") == "html"
            if not spec_result.get("ok"):
                yield json.dumps({
                    "status": "error",
                    "errors": list(spec_result.get("errors") or []),
                    "warnings": spec_warnings,
                    "instruction": (
                        "Cannot compose: fix the listed spec problems, then call "
                        "compose_slides again."
                    ),
                })
                return

        generated = []
        errors = []
        summaries = {}
        total = sum(len(g["slugs"]) for g in slide_groups)
        done_count = 0

        try:
            # Prefetch static composer parts (role prompt + refs) via composition
            yield {"status": "prefetching", "message": "Loading references..."}
            composer_cfg = MODES["html_composer" if html_deck else "composer"]
            compose_mode = "html" if html_deck else None
            composer_system, composer_history = await asyncio.to_thread(
                resolve_parts, composer_cfg.parts, mcp_client=mcp_client, context={}
            )
            static_prompt = composer_system

            # Determine if the composer model supports prompt caching
            from model_profiles import MODEL_PROFILES
            _profile = MODEL_PROFILES.get(model_id)
            _cache_enabled = (_profile.cache_strategy == "auto") if _profile else True

            progress_q: queue.Queue = queue.Queue()
            # Group number -> orchestrator messages its composer never read (set before
            # the group's future is done).
            undelivered: dict[int, list[str]] = {}

            def run_group(gi: int, group: dict, inbox=None) -> dict:
                """Run a single composer group in a thread (``inbox``: its messages from
                the orchestrator)."""
                slugs_label = ", ".join(group["slugs"])
                if stop.is_set():
                    return {"slugs": [], "response": "cancelled"}
                progress_q.put_nowait({"group": gi + 1, "total_groups": len(slide_groups), "slugs": slugs_label, "status": "starting"})

                # The composer's history opens like an interactive composer's session:
                # the spawn instruction, then its own start_composing call with the
                # deck payload as the result. The run continues from there.
                deck_part = _start_composing(mcp_client, deck_id, group["slugs"], compose_mode) if mcp_client else {}
                opening: list[dict] = [{
                    "role": "user",
                    "content": [{"text": (
                        f"deck_id: {deck_id}\n"
                        f"assigned_slugs: {', '.join(group['slugs'])}\n"
                        + ("mode: html\n" if compose_mode == "html" else "")
                        + f"task_instruction: {group['instruction']}"
                    )}],
                }]
                if deck_part:
                    opening.extend(_replay_start_composing(deck_id, group["slugs"], deck_part, compose_mode))

                consecutive_errors = 0

                last_tool_id = ""
                last_input_by_tid: dict[str, dict] = {}

                def _on_event(**kwargs):
                    nonlocal last_tool_id
                    tu = kwargs.get("current_tool_use")
                    if tu:
                        tid = tu.get("toolUseId", "")
                        name = tu.get("name", "")
                        if not tid or not name:
                            return
                        if tid != last_tool_id:
                            last_tool_id = tid
                            progress_q.put_nowait({"group": gi + 1, "slugs": slugs_label, "tool": name, "toolUseId": tid})
                        # Early-emit input once it becomes JSON-parseable
                        raw = tu.get("input", "")
                        parsed: dict | None = None
                        if isinstance(raw, dict) and raw:
                            parsed = raw
                        elif isinstance(raw, str) and raw:
                            try:
                                p = json.loads(raw)
                                if isinstance(p, dict):
                                    parsed = p
                            except (ValueError, TypeError):
                                parsed = None
                        if parsed and parsed != last_input_by_tid.get(tid):
                            last_input_by_tid[tid] = parsed
                            progress_q.put_nowait({"group": gi + 1, "slugs": slugs_label, "tool": name, "toolUseId": tid, "input": parsed})

                # Per-group MCP isolation: create a fresh MCPClient scoped to this
                # group so a session death cannot cascade to other groups. Started
                # here and stopped in finally after the composer run completes.
                #
                # The group index is part of the Mcp-Session-Id so that AgentCore
                # still hands each group its own microVM (sharing one id across
                # groups would route them all to the same microVM and defeat the
                # isolation above, while they run in parallel). Keeping the id
                # stable per group means a repeat compose in the same user session
                # reuses that group's microVM instead of starting a new one.
                _group_session_id = f"{session_id}-g{gi + 1}" if session_id else ""
                _group_mcp = composer_mcp_factory(_group_session_id) if composer_mcp_factory else None
                _group_tools = list(mcp_servers)
                if _group_mcp is not None:
                    _group_tools[0] = _group_mcp  # replace Presentation Maker MCP
                _group_tools.extend(_extra_tools)
                # Hard-stop guard: cancels the composer agent if tool loop/cap
                # is detected (complements the soft ERROR_LIMIT_PROMPT nudge).
                from resilience import LoopGuard
                guard = LoopGuard(
                    max_tool_calls=int(os.environ.get("COMPOSER_MAX_TOOL_CALLS", "150")),
                )
                if inbox is not None:
                    _group_tools.append(make_report_tool(messaging, tool_use_id, gi + 1, group["slugs"],
                                                         stopped=stop.is_set))
                    # Nothing is delivered once the guard stopped it: the cancelled call's
                    # result is never read, so a message stays unread (and reported).
                    inbox_kwargs = {"plugins": [SteerInbox(inbox, stopped=lambda: stop.is_set() or guard.cancelled,
                                                           prefix=COMPOSER_MESSAGE_PREFIX)]}
                else:
                    inbox_kwargs = {}

                composer = Agent(
                    system_prompt=[
                        {"text": static_prompt},
                        *([ {"cachePoint": {"type": "default"}} ] if _cache_enabled else []),
                    ],
                    messages=[*composer_history, *opening],
                    tools=_group_tools,
                    model=model,
                    callback_handler=_on_event,
                    hooks=[LiftToolResultImages(), DiscardThinkingOnlyMaxTokens(), NudgeAfterMaxTokens()],
                    # One tool call at a time: a get_preview in the same message as an
                    # edit runs after the edit, so it shows the edited slide.
                    tool_executor=SequentialToolExecutor(),
                    trace_attributes={
                        "user.id": user_id,
                        "session.id": session_id,
                        "deck.id": deck_id,
                        "group.index": gi,
                        "group.slugs": ",".join(group["slugs"]),
                        "model.id": model_id,
                        "purpose": "compose",
                    },
                    **inbox_kwargs,
                )
                composer.hooks.add_callback(AfterInvocationEvent, log_usage)

                async def _before_tool(event: BeforeToolCallEvent):
                    if consecutive_errors >= ERROR_LIMIT:
                        event.cancel_tool = ERROR_LIMIT_PROMPT
                        return
                    tu = event.tool_use
                    progress_q.put_nowait({
                        "group": gi + 1, "slugs": slugs_label,
                        "tool": tu.get("name", ""), "toolUseId": tu.get("toolUseId", ""),
                        "input": tu.get("input", {}),
                    })

                async def _after_tool(event: AfterToolCallEvent):
                    tu = event.tool_use
                    is_err = isinstance(event.result, dict) and event.result.get("status") == "error"
                    # Consecutive tool-error tripwire: after ERROR_LIMIT failures
                    # in a row, the next _before_tool call will cancel the tool
                    # and hand the LLM ERROR_LIMIT_PROMPT. Success resets.
                    nonlocal consecutive_errors
                    if is_err:
                        consecutive_errors += 1
                        if consecutive_errors == ERROR_LIMIT:
                            progress_q.put_nowait({
                                "group": gi + 1, "slugs": slugs_label,
                                "status": "error_limit",
                            })
                    else:
                        consecutive_errors = 0
                    progress_q.put_nowait({
                        "group": gi + 1, "slugs": slugs_label,
                        "toolResult": tu.get("toolUseId", ""),
                        "toolStatus": "error" if is_err else "success",
                    })

                composer.hooks.add_callback(BeforeToolCallEvent, gate_tool_call)
                composer.hooks.add_callback(BeforeToolCallEvent, _before_tool)
                composer.hooks.add_callback(AfterToolCallEvent, _after_tool)
                composer.hooks.add_callback(AfterToolCallEvent, guard.after_tool)

                max_retries = 2
                try:
                    for attempt in range(max_retries + 1):
                        try:
                            # continue from the opening history; the turn's stop event cancels it
                            response = composer(None, cancel_signal=stop)
                            # Nothing is sent to the composer from here on; a message that
                            # came after its last step still reaches it, unless the guard
                            # stopped it (no run past the guard; the message is reported).
                            closing = inbox is not None and not guard.cancelled
                            late = messaging.close(tool_use_id, gi + 1) if closing else []
                            if late and not stop.is_set():
                                response = composer([{"text": COMPOSER_MESSAGE_PREFIX + text} for _, text in late],
                                                    cancel_signal=stop)
                            if stop.is_set():
                                return {"slugs": [], "response": "cancelled"}
                            if guard.cancelled:
                                progress_q.put_nowait({
                                    "group": gi + 1, "slugs": slugs_label,
                                    "status": "guard_stopped", "reason": guard.cancel_reason,
                                })
                                # A failed group: the slides it had not reached are unfinished.
                                raise GuardStopped(f"stopped by the repeat guard: {guard.cancel_reason}")
                            progress_q.put_nowait({"group": gi + 1, "slugs": slugs_label, "status": "done"})
                            return {"slugs": group["slugs"], "response": str(response)}
                        except GuardStopped:
                            raise
                        except Exception as e:
                            if attempt < max_retries and not stop.is_set():
                                if inbox is not None:
                                    messaging.reopen(tool_use_id, gi + 1)  # closed before a late re-run
                                progress_q.put_nowait({
                                    "group": gi + 1, "slugs": slugs_label,
                                    "status": "retrying", "attempt": attempt + 1, "error": str(e),
                                })
                                continue
                            raise
                finally:
                    # Release the per-group MCPClient's background thread.
                    if _group_mcp is not None:
                        try:
                            _group_mcp.stop(None, None, None)
                        except Exception:
                            logger.warning("group MCP stop failed", exc_info=True)

            def run_messaged_group(gi: int, group: dict) -> dict:
                """run_group with the group's inbox registered while it runs."""
                if messaging is None:
                    return run_group(gi, group)
                inbox = messaging.register(tool_use_id, gi + 1, group["slugs"], stopped=stop.is_set)
                try:
                    return run_group(gi, group, inbox)
                finally:
                    unread = messaging.unregister(tool_use_id, gi + 1)
                    if unread:
                        undelivered[gi + 1] = [text for _, text in unread]

            # Launch all groups in thread pool
            pool = ThreadPoolExecutor(max_workers=max_concurrency)
            try:
                futures = {pool.submit(run_messaged_group, gi, g): gi for gi, g in enumerate(slide_groups)}

                while futures and not stop.is_set():
                    while not progress_q.empty():
                        try:
                            yield progress_q.get_nowait()
                        except queue.Empty:
                            break

                    done_futures = [f for f in futures if f.done()]
                    for f in done_futures:
                        gi = futures.pop(f)
                        group = slide_groups[gi]
                        slugs_label = ", ".join(group["slugs"])
                        try:
                            result = f.result()
                            generated.extend(result["slugs"])
                            done_count += len(result["slugs"])
                            summaries[slugs_label] = result["response"]
                            yield {"group": gi + 1, "slugs": slugs_label, "status": "done", "done": done_count, "total": total}
                        except Exception as e:
                            failed = {
                                "group_index": gi + 1,
                                "slugs": group["slugs"],
                                "instruction": group.get("instruction", ""),
                                "error": str(e),
                            }
                            if undelivered.get(gi + 1):
                                failed["undelivered_messages"] = undelivered[gi + 1]
                            errors.append(failed)
                            yield {"group": gi + 1, "slugs": slugs_label, "status": "error", "error": str(e)}

                    if futures:
                        # await, not time.sleep: the turn's event loop keeps running
                        # (Strands' cancel watcher, keepalives) while composers work.
                        await asyncio.sleep(0.2)
            except (asyncio.CancelledError, GeneratorExit):
                stop.set()  # before the finally: shut the pool down without waiting
                raise
            finally:
                # Cancelled: leave without waiting. A composer thread can be blocked in a
                # model stream read or a tool call; it stops on its own at the next check
                # of the stop event, and the write gate covers a process that is stopping.
                pool.shutdown(wait=not stop.is_set(), cancel_futures=stop.is_set())

            while not progress_q.empty():
                try:
                    yield progress_q.get_nowait()
                except queue.Empty:
                    break

        except Exception as e:
            # Infrastructure failure (prefetch etc.) — record each unfinished
            # group separately so they stay individually retryable.
            phase = "prefetch" if not generated else "compose"
            for gi, g in enumerate(slide_groups):
                remaining = [s for s in g["slugs"] if s not in generated]
                if remaining:
                    errors.append({
                        "group_index": gi + 1,
                        "slugs": remaining,
                        "instruction": g.get("instruction", ""),
                        "error": str(e),
                        "phase": phase,
                    })

        # Post-compose: build PPTX + assemble report
        cancelled = stop.is_set()
        if not cancelled:
            yield {"status": "building", "message": "Building the HTML deck..." if html_deck else "Building final PPTX..."}
        partial = bool(errors) and bool(generated)
        report = {
            "status": "cancelled" if cancelled else ("partial" if partial else ("failed" if errors else "completed")),
            "generated_slides": generated,
            "failed_groups": errors,
            "partial": partial,
            "summaries": summaries,
        }
        if spec_warnings:
            report["spec_warnings"] = spec_warnings
        log_slides_composed(
            user_id=user_id, session_id=session_id, deck_id=deck_id,
            generated=len(generated), total=total, status=report["status"],
        )
        if cancelled:
            report["notice"] = CANCELLED_NOTICE
        elif errors:
            failed_slugs = sorted({s for e in errors for s in e["slugs"]})
            report["notice"] = (
                f"{len(generated)}/{total} slides were generated; groups covering "
                f"{failed_slugs} failed. Successfully generated slides do NOT need "
                "regeneration. Tell the user which slides failed and why, and offer "
                "to retry — on retry, call compose_slides again with ONLY the failed "
                "groups (reuse each group's slugs and instruction from failed_groups)."
            )
            if any("undelivered_messages" in e for e in errors):
                report["notice"] += (
                    " A failed group's undelivered_messages were sent to its composer but "
                    "never read: carry them into that group's instruction on retry."
                )

        if generated and mcp_client and not cancelled:
            # Finalize the deck (generate_pptx: PPTX, or output.html for an HTML deck)
            try:
                # Cancelled mid-build, the server's build still ends with one upload of
                # a whole file, as it did when the stop waited for it; no retry starts.
                build_result = await asyncio.to_thread(
                    call_tool_with_retry,
                    mcp_client,
                    tool_use_id=f"build-{uuid.uuid4().hex[:8]}",
                    name="generate_pptx",
                    arguments={"deck_id": deck_id},
                    stop=stop,
                )
                build_text = ""
                for item in build_result.get("content", []):
                    if isinstance(item, dict) and "text" in item:
                        build_text += item["text"]
                report["build"] = build_text
            except WorkStopped:
                # Stopped in the build's retry backoff (before cancel_all ran): no build.
                report["status"] = "cancelled"
                report["notice"] = CANCELLED_NOTICE
            except Exception as e:
                report["build_error"] = str(e)

            # Compare generated slides with the already-validated outline slugs.
            missing = [slug for slug in outline_slugs if slug not in generated]
            extra = [slug for slug in generated if slug not in outline_slugs]
            report["outline_check"] = {
                "expected": outline_slugs,
                "missing": missing,
                "extra": extra,
            }

        yield json.dumps(report)

    return compose_slides
