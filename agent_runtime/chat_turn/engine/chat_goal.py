"""The goal door — upstream's ``GoalManager`` on a persona chat root (dispatcher plan §5, stage B3).

``RT-GOAL-ENGINE-DOOR``: one goal vocabulary serves chat and Work. The goal state, its judge and its
continuation are upstream's own (``hermes_cli.goals.GoalManager(session_id)``, persisted in SessionDB
``state_meta``; ``tui_gateway.prompt_turn`` judges each turn and sends the next). This module adds the five
operator verbs ``set | status | pause | resume | clear`` as one table (:data:`OPS`), behind
``runtime.chat.goal.<op>`` (``rpc_methods/chat_goal.py``), and :func:`arm`, a Work row's goal.

``arm`` is ``GoalManager.set`` with a ``GoalContract`` drawn from the brief's acceptance, then one
``add_gate`` per test command (owner ruling 2026-10-18: gates from the brief's test commands, on by
default for ``UNTIL_DONE``). Refusals raise the caller's own refusal (``execute``'s ``refused``) with
``invalid_request`` or ``no_goal``.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from enum import StrEnum
from typing import Any

from session_rules.automation import DEFAULT_MAX_TURNS

__layer__ = "stores"
__all__ = [
    "MAX_PASSES",
    "OPS",
    "GoalOp",
    "arm",
    "decode_goal",
    "execute",
    "manager",
    "wire",
]

#: The most passes an ``UNTIL_DONE`` Work run takes (``RT-WORK-CLAIM-RUNS-UNTIL-DONE``): upstream's own
#: default goal budget (``session_rules.automation.DEFAULT_MAX_TURNS``), bound here so a config cannot widen
#: it and ``runtime.work.capabilities`` can say it. The run passes it as ``max_turns`` explicitly.
MAX_PASSES = DEFAULT_MAX_TURNS

_CONTRACT_KEYS = ("outcome", "verification", "constraints", "boundaries", "stop_when")
_MAX_GATES = 8


class GoalOp(StrEnum):
    SET = "set"
    STATUS = "status"
    PAUSE = "pause"
    RESUME = "resume"
    CLEAR = "clear"


def decode_goal(raw: str) -> Any:
    """Decode an existing goal with the engine's codec. Unlike load_goal, propagate corruption."""
    from hermes_cli.goals import GoalState

    state = GoalState.from_json(raw)
    if state.status not in {"active", "paused", "done", "cleared"} or not state.goal.strip():
        raise ValueError("invalid stored goal")
    return state


def manager(session_id: str) -> Any:
    """``GoalManager(session_id)`` in the chat's own store — imported on use: the goal engine is upstream's.

    The goal lives with the chat's session, in the store that holds its transcript
    (``chat_heads.resolve_conversation_chat_scope``): that is where the turn engine's goal loop reads it
    (``tui_gateway.prompt_turn._goal_followup_after_turn``, on the session's profile scope) and where a
    compression moves it (``agent.compression_automation``). Every call into the manager runs bound to
    that store's home (:class:`_ChatStoreGoal`).
    """

    return _ChatStoreGoal(session_id)


def _chat_store_home(session_id: str) -> Any:
    from pathlib import Path

    from agent_runtime.chats import resolve_conversation_chat_scope

    path = getattr(resolve_conversation_chat_scope(session_id=session_id), "db_path", None)
    return Path(path).parent if path else None


class _ChatStoreGoal:
    """Upstream's ``GoalManager`` for one chat, every call bound to the chat store's home."""

    def __init__(self, session_id: str) -> None:
        from hermes_cli.goals import GoalManager

        self._home = _chat_store_home(session_id)
        with self._bound():
            self._manager = GoalManager(session_id)

    def _bound(self):
        import contextlib

        if self._home is None:
            return contextlib.nullcontext()
        from agent_runtime.install_roots import process_home_scope

        return process_home_scope(self._home)

    def __getattr__(self, name: str) -> Any:
        value = getattr(self._manager, name)
        if not callable(value):
            return value

        def call(*args: Any, **kwargs: Any) -> Any:
            with self._bound():
                return value(*args, **kwargs)

        return call


def _contract(fields: Mapping[str, Any]) -> Any:
    from hermes_cli.goals import GoalContract

    return GoalContract(**{key: " ".join(str(fields.get(key) or "").split()) for key in _CONTRACT_KEYS})


def arm(root_session_id: str, objective: str, *, acceptance: str = "", gates: tuple[str, ...] = (),
        max_turns: int | None = None, goals: Callable[[str], Any] = manager) -> Any:
    """Set the root's goal: the objective, the acceptance as its contract, one gate per test command."""

    goal = goals(root_session_id)
    verification = "; ".join(gates)
    goal.set(objective, max_turns=max_turns,
             contract=_contract({"outcome": acceptance, "verification": verification}))
    _add_gates(goal, gates)
    return goal


def _add_gates(goal: Any, gates: Any) -> None:
    for command in [str(c) for c in gates if str(c).strip()][:_MAX_GATES]:
        goal.add_gate(command)


def wire(session_id: str, goal: Any) -> dict[str, Any]:
    """The goal's state as the reply's ``goal`` block; ``status: none`` when the root holds none."""

    state = goal.state
    if state is None:
        return {"session_id": session_id, "status": "none", "run": None}
    return {
        "session_id": session_id, "status": state.status, "goal": state.goal, "turns_used": state.turns_used,
        "max_turns": state.max_turns, "paused_reason": state.paused_reason, "last_verdict": state.last_verdict,
        "last_reason": state.last_reason, "contract": state.contract.to_dict(),
        "gates": [{"command": g.command, "last_exit_code": g.last_exit_code, "attempts": g.attempts}
                  for g in state.gates],
        "status_line": goal.status_line(), "run": None,
    }


# ── the operator verbs, one table ─────────────────────────────────────────


#: The refusal kinds the operator verbs raise, spelled as the Work refusal vocabulary spells them; the caller
#: hands in what a refusal is (``refused(kind, detail)``), so the goal door names no Work type.
REFUSED_INVALID = "invalid_request"
REFUSED_NO_GOAL = "no_goal"

#: ``refused(kind, detail)`` -> the exception the caller wants raised for a refusal.
Refused = Callable[[str, str], Exception]


def _session(params: Mapping[str, Any], refused: Refused) -> str:
    session = str(params.get("session_id") or "").strip()
    if not session:
        raise refused(REFUSED_INVALID, "session_id is required")
    return session


def _require(goal: Any, refused: Refused) -> Any:
    if not goal.has_goal():
        raise refused(REFUSED_NO_GOAL, goal.session_id)
    return goal


def _set(goal: Any, params: Mapping[str, Any], refused: Refused) -> None:
    text = str(params.get("goal") or "").strip()
    gates = params.get("gates") or []
    max_turns = params.get("max_turns")
    if not text or not isinstance(gates, list) or not all(isinstance(g, str) for g in gates) or (
            max_turns is not None and (not isinstance(max_turns, int) or max_turns < 1)):
        raise refused(REFUSED_INVALID, "goal text, gates as strings, max_turns >= 1")
    contract = params.get("contract") if isinstance(params.get("contract"), Mapping) else {}
    goal.set(text, max_turns=max_turns, contract=_contract(contract))
    _add_gates(goal, gates)


OPS: dict[GoalOp, Callable[[Any, Mapping[str, Any], Refused], Any]] = {
    GoalOp.SET: _set,
    GoalOp.STATUS: lambda goal, _params, _refused: None,
    GoalOp.PAUSE: lambda goal, params, refused: _require(goal, refused).pause(
        str(params.get("reason") or "operator-paused")),
    GoalOp.RESUME: lambda goal, _params, refused: _require(goal, refused).resume(),
    GoalOp.CLEAR: lambda goal, _params, refused: _require(goal, refused).clear(),
}


def execute(op: str, params: Mapping[str, Any], *, refused: Refused,
            goals: Callable[[str], Any] = manager) -> dict[str, Any]:
    """Run one goal verb on ``params["session_id"]``; the goal's state after it. A refusal raises
    ``refused(kind, detail)``, the caller's own refusal (``runtime.chat.goal.*`` hands in Work's)."""

    try:
        verb = GoalOp(op)
    except ValueError as exc:
        raise refused(REFUSED_INVALID, f"unknown goal verb {op!r}") from exc
    session = _session(params, refused)
    goal = goals(session)
    OPS[verb](goal, params, refused)
    return {"goal": wire(session, goals(session))}
