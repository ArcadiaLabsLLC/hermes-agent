"""The operator turn's agent: what it hears of its tool calls (the live-turn registry, the time check, a patch's diff), the
session's one construction, the chat's speed, and the chat-root binding with its compaction threshold.
"""

from __future__ import annotations

from functools import partial
import logging
from typing import TYPE_CHECKING

from typing import Any

import agent_runtime.chat_turn.engine.live_turns as live_turns
from agent_runtime.chat_media import record_patch_diff
from agent_runtime.chat_turn.engine.operator_turn_runtime import _run_transport
from agent_runtime.chat_turn.engine.profile_runner.chat_compaction_cap import cap_chat_compaction
from agent_runtime.chat_turn.engine.profile_runner.tool_payloads import PATCH_TOOLS, safe_label, started_call

if TYPE_CHECKING:
    from agent_runtime.chat_turn.engine.operator_turn_policy import OperatorTurn

__layer__ = "lanes"

logger = logging.getLogger(__name__)

__all__ = ["build_turn_state", "tool_started", "tool_finished", "apply_chat_speed", "bind_turn_rules", "bind_chat_root", "apply_compaction"]


def build_turn_state(turn: OperatorTurn) -> None:
    turn.turn_state = {"tool_start_callback": partial(tool_started, turn),
                       "tool_complete_callback": partial(tool_finished, turn)}


def tool_started(turn: OperatorTurn, call_id: Any = None, tool_name: Any = None, args: Any = None, **_more: Any) -> None:
    """A call begins, on its own thread: the live-turn registry names it, and the wall's checkpoint opens before more
    work starts when the turn has no time left for it. Neither may cost the call."""

    try:
        live_turns.tool_started(turn.request.turn_id, safe_label(call_id), safe_label(tool_name),
                                **started_call(safe_label(tool_name), args))
    except Exception:
        logger.warning("a running tool call is not shown", exc_info=True)
    try:
        # MUTATION: leave the gate out and test_the_tool_start_seam_actually_consults_the_checkpoint reddens.
        turn.wall_checkpoint.gate()
    except Exception:
        logger.warning("the turn's time was not checked before a tool call", exc_info=True)


def tool_finished(turn: OperatorTurn, call_id: Any = None, tool_name: Any = None, args: Any = None, result: Any = None,
                  **_more: Any) -> None:
    """A call ended: it leaves the registry, and a patch leaves its diff where the chat's reader opens it."""

    live_turns.tool_finished(turn.request.turn_id, safe_label(call_id))
    # MUTATION: skip the write and test_artifact_authority's patch has no diff to open.
    if str(tool_name or "").lower() in PATCH_TOOLS:
        record_patch_diff(result, root_session_id=turn.request.root_chat_session_id)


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
    from agent_runtime.workspace_checkpoints import TurnCheckpointRecorder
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
    # Persona-chat continuity deliberately keeps a stable logical
    # root while native compression advances to a child SessionDB
    # tip.  Hermes' global default is in-place compaction, which
    # cannot express that lineage (and makes the Launcher observe
    # depth=0 forever), so this lane must always use rotation.
    agent.compression_in_place = False
    compressor = getattr(agent, "context_compressor", None)
    if compressor is not None:
        apply_compaction(compressor)


def apply_compaction(compressor: Any) -> None:
    from agent_runtime.runtime_config import mission_chat_compaction_threshold_tokens

    cap_chat_compaction(compressor, mission_chat_compaction_threshold_tokens())
