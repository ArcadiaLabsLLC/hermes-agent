"""The operator chat's turn, run on the serve's in-process gateway engine (one turn engine).

This module holds the caller, :func:`run_turn`; the rest of the turn lives in its sibling modules:
``operator_gateway_records`` (the shared records and lock), ``operator_gateway_door`` (the gateway's seams:
``construct``, ``pin_session``, the turn door, ``inline_turn``), ``operator_gateway_session`` (the store's gateway and
the chat's session actor, ``open_actor``), ``operator_gateway_goal`` (``EngineJudgedGoal``, ``release_turn``) and
``operator_harness_notice`` (harness notices and the delivery repeat breaker).

Row ``RT-ONE-TURN-ENGINE-FOR-OPERATOR-CHAT-AND-INTELLIGENCE-CHAT``; plan
``docs/agent-runtime-harness/planned/operator-chat-on-the-gateway-engine-2026-11-21.md``. An
Intelligence conversation runs ``tui_gateway``'s ``prompt.submit`` on an in-process session
(``conversations/in_process_peer.py``); a Mission Control chat turn now runs the SAME function on a
gateway session of its own with ``source`` ``operator_gateway_records.OPERATOR_SOURCE``, resumed on the chat's tip
in the store that holds the chat (the runner's ``session_db``: the persona's profile store, or the head's).

What the operator lane decides about a turn (``operator_turn_policy.OperatorTurn``: scopes, budgets,
MCP admission, the persona's prompt policy, the tool block, the live-turn registry) is supplied to the
gateway as session policy through fork seams it calls:

* construction — the gateway's ``agent_factory._make_agent`` asks ``worker_app_functions.operator_agent``
  first, which hands an operator session's build to ``operator_gateway_door.construct``: the agent the turn's
  policy builds (``OperatorTurn.construct_agent``, the one builder of an operator chat's agent), with the turn door
  installed;
* the turn — ``worker_app_functions.bind_app_function_turn`` pins the session's model (``operator_gateway_door.pin_session``), and the
  door wraps the agent's ``run_conversation``: the gateway calls it from its own turn thread and the door runs
  the turn's policy (``OperatorTurn.converse``) around the real call there. The policy's scopes go in the
  door, not in ``bind``: the gateway binds its own profile scope after ``bind``, and the persona's profile
  must be the innermost binding of the turn.

The caller (:func:`run_turn`) acquires the chat's actor (the resident registry still decides when one
is built), submits an empty-text turn to the session (the agent writes the turn's user row, one
transcript), and waits for the door to hand back the turn's ``(raw result, agent, timing)`` or its
exception. A turn the gateway starts by itself on an operator session reaches the door with no pending
operator turn: its goal continuation runs nothing (the gateway judged; the operator settle continues,
``operator_gateway_goal.EngineJudgedGoal``), and a completion its notification poller claimed is delivered as an
operator turn of the chat, run inline on this session's agent (``operator_gateway_door.inline_turn``).
"""

from __future__ import annotations

from collections import deque
from typing import Any

from agent_runtime.chat_turn.engine.operator_gateway_goal import _goal_mark, _last_turn, _unreleased
from agent_runtime.chat_turn.engine.operator_gateway_records import _lock, _StorePeer, _Turn
from agent_runtime.chat_turn.engine.operator_gateway_session import _gateway_call

__layer__ = "lanes"
__all__ = ["run_turn"]

#: How long a turn may run past its wall budget before the caller stops waiting for the door.
_WAIT_GRACE_SECONDS = 60.0


def run_turn(execution: Any, agent: Any) -> tuple[Any, Any, dict]:
    """Submit one operator turn to ``agent``'s gateway session and wait for the door's outcome."""

    from agent_runtime.chat_turn.engine.profile_runner.errors import ProfileRunnerError
    from agent_runtime.vocabulary import positive_float

    actor = getattr(agent, "_operator_gateway_actor", None)
    if actor is None:
        raise ProfileRunnerError("the chat's gateway session is gone")
    # No text of its own: the gateway writes no submit row, the door supplies the composed message,
    # and the agent writes the turn's user row as the operator lane always has (one transcript).
    turn = _Turn(execution, "", agent=agent, home=actor.home)
    turn.goal_before = _goal_mark(actor.home, getattr(agent, "session_id", None))
    root = execution.request.root_chat_session_id
    cmid = execution.request.client_message_id
    with _lock:
        if actor.closed or actor.peer.closed:
            raise ProfileRunnerError("the chat's gateway session is gone")
        actor.peer.pending.setdefault(actor.sid, deque()).append(turn)
        if root:
            _last_turn[root] = turn
        if cmid:
            _unreleased[str(cmid)] = turn
        else:
            turn.released.set()
    try:
        reply = _gateway_call(actor.peer, "prompt.submit", {"session_id": actor.sid, "text": "", "queued": True})
    except BaseException:
        _withdraw(actor.peer, actor.sid, turn)
        raise
    if reply.get("status") not in {"streaming", "queued"}:
        _withdraw(actor.peer, actor.sid, turn)
        raise ProfileRunnerError(f"the gateway did not take the turn: {reply.get('status')}")
    wall = positive_float(execution.request.max_wall_seconds)
    if not turn.done.wait(None if wall is None else wall + _WAIT_GRACE_SECONDS):
        _withdraw(actor.peer, actor.sid, turn)
        turn.settled.set()
        raise ProfileRunnerError("the gateway never ran the turn")
    if turn.error is not None:
        raise turn.error
    return turn.outcome


def _withdraw(peer: _StorePeer, sid: str, turn: _Turn) -> None:
    with _lock:
        queue = peer.pending.get(sid)
        if queue and turn in queue:
            queue.remove(turn)
            if not queue:
                peer.pending.pop(sid, None)
