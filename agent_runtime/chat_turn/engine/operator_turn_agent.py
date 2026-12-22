"""The operator turn's agent: the turn's callbacks (status, tool progress feeding the live-turn registry), the
session's one construction, the chat's speed, and the chat-root binding with its compaction threshold.
"""

from __future__ import annotations

from functools import partial
from typing import TYPE_CHECKING

import time
from typing import Any

import agent_runtime.chat_turn.engine.live_turns as live_turns
from agent_runtime.chat_turn.engine.operator_turn_runtime import _blocked_tool_names_for_run, _enabled_toolsets_for_run, _local_engine_construction_kwargs, _run_transport
from agent_runtime.chat_turn.engine.profile_runner.chat_compaction_receipt import _apply_chat_compaction_threshold
from agent_runtime.chat_turn.engine.profile_runner.progress import ToolFinishJoin, _progress_adapter
from agent_runtime.chat_turn.engine.profile_runner.status import _emit_request_timing, _profile_status_callback
from agent_runtime.chat_turn.engine.operator_agent_build import build_agent
from agent_runtime.chat_turn.engine.turn_reasoning import turn_reasoning_config
from agent_runtime.chat_turn.engine.user_row_marker import stage_persona_chat_user_row_marker

if TYPE_CHECKING:
    from agent_runtime.chat_turn.engine.operator_turn_policy import OperatorTurn

__layer__ = "lanes"

__all__ = ["build_turn_state", "observe_tool_started", "observe_tool_finished", "construct_agent", "apply_chat_speed", "bind_turn_rules", "bind_chat_root", "apply_compaction"]


def build_turn_state(turn: OperatorTurn) -> None:
    request, budget_guard = turn.request, turn.budget_guard
    # The run's reasoning_config: the instance's effort, else the profile's
    # (``turn_reasoning_config``). The transport reads params["reasoning_config"].
    reasoning_config = turn_reasoning_config(request, turn.runtime.get("model") or request.model)
    if reasoning_config is not None:
        turn.reasoning_kwargs["reasoning_config"] = reasoning_config
    # T3 (2026-08-09): the turn-scoped state a RESIDENT actor needs
    # refreshed, resolved from the REQUEST rather than read back off a
    # throwaway agent. This is what makes the construction below lazy:
    # `_prepare_resident_persona_chat_agent` used to consume exactly
    # these seven values from a freshly built agent, which is why one had
    # to be constructed (~1.4-1.8 s, tool setup dominated) even on the
    # warm serve lane where it was immediately discarded on reuse.
    # One finished tool call, one published event: upstream's
    # ``tool.completed`` progress half is held here and folded into the
    # ``run.tool.finished`` event that claims it (``ToolFinishJoin``).
    tool_finish_join = ToolFinishJoin()
    echo = turn.reply_echo
    turn.turn_state = {
        "status_callback": _profile_status_callback(request, turn.timing),
        # Kept on ONE line each, exactly as in the construction call this
        # was lifted out of: ``test_s55_registered_events_have_emitters``
        # witnesses that these two event labels are supplied by the RUNNER
        # rather than written at the sink, and it witnesses that by
        # matching the call's SOURCE TEXT — so a purely cosmetic wrap here
        # reads to that gate as "the runner stopped naming the label".
        "tool_progress_callback": _progress_adapter(request.progress_callback, "run.progress", guard=budget_guard, join=tool_finish_join, echo=echo),
        "tool_start_callback": _progress_adapter(request.progress_callback, "run.tool.started", guard=budget_guard, observe=partial(observe_tool_started, turn), echo=echo),
        "tool_complete_callback": _progress_adapter(
            request.progress_callback, "run.tool.finished", guard=budget_guard,
            observe=partial(observe_tool_finished, turn), join=tool_finish_join,
            root_session_id=request.root_chat_session_id,
        ),
        "clarify_callback": request.clarify_callback,
        # Header-only codex cache-scope hint; the default factory applies
        # it to the constructed agent (never to session/transcript load).
        "cache_scope_id": request.cache_scope_id,
        "max_iterations": request.max_iterations,
    }


def observe_tool_started(turn: OperatorTurn, args: tuple[Any, ...], payload: dict[str, Any]) -> None:
    """Feed a ``run.tool.started`` call into the live-turn registry (worker thread)."""

    live_turns.tool_started(
        turn.request.turn_id,
        payload.get("tool_call_id"),
        payload.get("tool_name"),
        preview=str(payload.get("command_full") or payload.get("summary") or ""),
        command=str(payload.get("command_full") or ""),
        timeout_seconds=payload.get("timeout_seconds"),
    )


def observe_tool_finished(turn: OperatorTurn, args: tuple[Any, ...], payload: dict[str, Any]) -> None:
    live_turns.tool_finished(turn.request.turn_id, payload.get("tool_call_id"))


def construct_agent(turn: OperatorTurn) -> Any:
    """Build the chat's agent for the engine's agent build (``operator_gateway_door.construct``)
    and time it: the session's one construction."""

    construction_kwargs = _local_engine_construction_kwargs()

    request, runtime, runner = turn.request, turn.runtime, turn.runner
    construct_started = time.perf_counter()
    built = build_agent(
        runner._agent_factory,
        provider=runtime.get("provider") or request.provider,
        model=runtime.get("model") or request.model or "",
        **_run_transport(request, runtime),
        api_key=runtime.get("api_key"),
        **construction_kwargs(runtime),
        **turn.reasoning_kwargs,
        enabled_toolsets=_enabled_toolsets_for_run(request, turn.admitted_servers),
        disabled_toolsets=request.disabled_toolsets,
        blocked_tool_names=_blocked_tool_names_for_run(request),
        # Only when set, so an injected factory that predates the knob keeps its signature.
        **({"chat_lane_defer_tools": list(request.chat_lane_defer_tools)}
           if request.chat_lane_defer_tools else {}),
        quiet_mode=request.quiet_mode,
        skip_context_files=request.skip_context_files,
        skip_memory=request.skip_memory,
        platform=request.platform,
        session_id=request.session_id,
        credential_pool=runner._credential_pool,
        session_db=runner._session_db if turn.resident_writer is None else turn.resident_writer,
        **turn.turn_state,
    )
    apply_chat_speed(turn, built)
    turn.timing["agent_construct_ms"] = _emit_request_timing(
        request, "agent_construct", construct_started
    )
    return built


def apply_chat_speed(turn: OperatorTurn, agent) -> None:
    if not turn.request.root_chat_session_id:
        return
    from agent_runtime.chats import apply_session_speed, resolved_session_controls

    controls = resolved_session_controls(turn.request.root_chat_session_id,
        provider=turn.runtime.get("provider") or turn.request.provider,
        model=turn.runtime.get("model") or turn.request.model,
        **_run_transport(turn.request, turn.runtime))
    apply_session_speed(agent, controls)


def bind_turn_rules(turn: OperatorTurn, agent: Any) -> None:
    """The chat's standing rule and speed on ``agent`` for this turn (the old engine's actor and a session
    authority's agent alike)."""

    from agent_runtime.chats import bind_standing_rule

    # MUTATION: drop this call and the warm-agent rule rows redden.
    bind_standing_rule(agent, turn.request.root_chat_session_id)
    apply_chat_speed(turn, agent)


def bind_chat_root(turn: OperatorTurn) -> None:
    request, agent = turn.request, turn.agent
    from agent_runtime.chats import TurnCheckpointRecorder
    manager = getattr(agent, "_checkpoint_mgr", None)
    if manager is not None:
        budget = turn.wall_checkpoint.budget
        manager.capture_work_budget = budget.seconds_until_checkpoint
        manager.lock_wait_budget = budget.remaining_seconds
        manager.history_observer = (
            TurnCheckpointRecorder(request.root_chat_session_id, request.client_message_id, manager)
            if request.root_chat_session_id and request.client_message_id else None)
    if not request.root_chat_session_id:
        return
    agent._persona_chat_root_session_id = request.root_chat_session_id
    agent._persona_chat_client_message_id = request.client_message_id
    agent._persona_chat_turn_id = request.turn_id
    # Type the user row the runtime is about to persist (relay
    # sender attribution). Single write path, marker or not.
    stage_persona_chat_user_row_marker(agent, request)
    # Persona-chat continuity deliberately keeps a stable logical
    # root while native compression advances to a child SessionDB
    # tip.  Hermes' global default is in-place compaction, which
    # cannot express that lineage (and makes the Launcher observe
    # depth=0 forever), so this lane must always use rotation.
    agent.compression_in_place = False
    compressor = getattr(agent, "context_compressor", None)
    if compressor is not None:
        apply_compaction(turn, compressor)


def apply_compaction(turn: OperatorTurn, compressor: Any) -> None:
    request, timing = turn.request, turn.timing
    # T5 (2026-08-09). ONE write path for "when does this chat
    # root compact", whether the number came from a per-turn
    # override or the lane default — see
    # `_apply_chat_compaction_threshold` for why the two must
    # not be separate assignments.
    if request.compression_threshold_tokens_override is not None:
        threshold_tokens = int(request.compression_threshold_tokens_override)
        if threshold_tokens <= 0:
            raise ValueError("compression threshold tokens must be positive")
        timing["chat_compaction"] = _apply_chat_compaction_threshold(
            compressor, threshold_tokens, source="turn_override"
        )
    else:
        from agent_runtime.runtime_config import mission_chat_compaction_threshold_tokens

        timing["chat_compaction"] = _apply_chat_compaction_threshold(
            compressor,
            mission_chat_compaction_threshold_tokens(),
            source="lane_default",
        )
    if request.compression_protect_first_n_override is not None:
        compressor.protect_first_n = max(
            0, int(request.compression_protect_first_n_override)
        )
    if request.compression_protect_last_n_override is not None:
        compressor.protect_last_n = max(
            0, int(request.compression_protect_last_n_override)
        )

