"""The goal door — upstream's ``GoalManager`` on a persona chat root (dispatcher plan §5, stage B3).

``RT-GOAL-ENGINE-DOOR``: one goal vocabulary serves chat and Work. The goal state is upstream's own
(``hermes_cli.goals.GoalManager(session_id)``, persisted in SessionDB ``state_meta``); this module
adds two things the runtime needs and upstream does not hold:

* the five operator verbs ``set | status | pause | resume | clear`` as one table (:data:`OPS`),
  behind ``runtime.chat.goal.<op>`` (``rpc_methods/chat_goal.py``);
* a :class:`GoalBinding` per root — which Work run owns the root's goal, the turn template its
  continuations are forged from, and where its gates run — so the after-turn hook
  (``work_store/persona_turn.py``) can continue or settle the run after a restart;
* a :class:`ChatGoalPark` per root whose goal NO run owns and the judge parked on ``wait`` — the
  settled turn's arguments, so the serve's waker (``chat_goal_loop.wake``) can forge its
  continuation when the barrier lifts.

``arm`` is ``GoalManager.set`` with a ``GoalContract`` drawn from the brief's acceptance, then one
``add_gate`` per test command (owner ruling 2026-10-18: gates from the brief's test commands, on by
default for ``UNTIL_DONE``). Refusals raise the caller's own refusal (``execute``'s ``refused``) with
``invalid_request``, ``no_goal`` or ``executor_busy``.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping
from dataclasses import asdict, dataclass, field, replace
from enum import StrEnum
from typing import Any

from session_rules.automation import DEFAULT_MAX_TURNS

from agent_runtime.chat_turn.locations import chat_goal_bindings_dir, chat_goal_binding_path, chat_goal_parks_dir, chat_goal_park_path
from agent_runtime.vocabulary import write_json_atomic

__layer__ = "stores"
__all__ = [
    "MAX_PASSES",
    "OPS",
    "ChatGoalPark",
    "GoalBinding",
    "GoalOp",
    "arm",
    "decode_goal",
    "bind",
    "binding",
    "bindings",
    "execute",
    "manager",
    "park",
    "parked",
    "run_pass",
    "unbind",
    "unpark",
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
    bound = binding(session_id)
    if state is None:
        return {"session_id": session_id, "status": "none", "run": bound.request_id if bound else None}
    return {
        "session_id": session_id, "status": state.status, "goal": state.goal, "turns_used": state.turns_used,
        "max_turns": state.max_turns, "paused_reason": state.paused_reason, "last_verdict": state.last_verdict,
        "last_reason": state.last_reason, "contract": state.contract.to_dict(),
        "gates": [{"command": g.command, "last_exit_code": g.last_exit_code, "attempts": g.attempts}
                  for g in state.gates],
        "status_line": goal.status_line(), "run": bound.request_id if bound else None,
    }


# ── the operator verbs, one table ─────────────────────────────────────────


#: The refusal kinds the operator verbs raise, spelled as the Work refusal vocabulary spells them; the caller
#: hands in what a refusal is (``refused(kind, detail)``), so the goal door names no Work type.
REFUSED_INVALID = "invalid_request"
REFUSED_NO_GOAL = "no_goal"
REFUSED_EXECUTOR_BUSY = "executor_busy"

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
    bound = binding(_session(params, refused))
    # MUTATION: drop this refusal and test_chat_goal_rpc's set-on-a-run's-chat row reddens (the run's goal
    # is replaced under it).
    if bound is not None:
        raise refused(REFUSED_EXECUTOR_BUSY, f"the chat's goal is Work run {bound.request_id}'s")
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


# ── which Work run owns a root's goal ─────────────────────────────────────


@dataclass(frozen=True)
class GoalBinding:
    root_session_id: str
    request_id: str
    rows: tuple[tuple[str, ...], ...]  # RowRef.items(): (slot, note, id)
    #: The persisted args of the run's first queued send; a continuation is these with a new message.
    turn_args: Mapping[str, Any] = field(default_factory=dict)
    #: The client message id of the run's latest queued send (its first, then each continuation's).
    cmid: str = ""
    turns: int = 0
    cwd: str | None = None
    #: An operator send was waiting when a turn ended; the next settle on the root continues.
    held: bool = False
    #: ``stop`` reached a running turn; its settle ends the run ``STOPPED``.
    stopping: bool = False
    #: Wall time the run began checking a pass that ended (the goal judge's model call), ``None`` otherwise.
    #: The pass's queue entry holds the root meanwhile, so ``running_work`` lists the run as running from it
    #: (RT-CHAT-HELD-BETWEEN-UNTIL-DONE-PASSES-LISTS-NOTHING-RUNNING); every bind after the check clears it.
    checking_since: float | None = None

    def advanced(self, **changes: Any) -> GoalBinding:
        return replace(self, **changes)


def bind(record: GoalBinding) -> GoalBinding:
    write_json_atomic(chat_goal_binding_path(record.root_session_id),
                      {**asdict(record), "rows": [list(r) for r in record.rows], "turn_args": dict(record.turn_args)})
    return record


def _read_binding(path: Any, *, strict: bool = False) -> GoalBinding | None:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        return GoalBinding(**{**raw, "rows": tuple(tuple(map(str, r)) for r in raw.get("rows") or [])})
    except FileNotFoundError:
        return None
    except (OSError, ValueError, TypeError):
        if strict:
            raise
        return None


def binding(root_session_id: str, *, strict: bool = False) -> GoalBinding | None:
    record = _read_binding(chat_goal_binding_path(root_session_id), strict=strict)
    if strict and record and record.root_session_id != root_session_id:
        raise ValueError("wrong goal binding")
    return record


def _records(directory: Any, read: Callable[[Any], Any]) -> list[Any]:
    """Every readable record in ``directory`` (an unreadable one is skipped, as a single read does)."""

    found = (read(path) for path in sorted(directory.glob("*.json"))) if directory.is_dir() else ()
    return [record for record in found if record is not None]


def bindings() -> list[GoalBinding]:
    """Every root a Work run's goal is bound to."""

    return _records(chat_goal_bindings_dir(), _read_binding)


def run_pass(root_session_id: str, client_message_id: Any) -> dict[str, Any]:
    """What a running turn's ``running_work`` row says when it is a pass of an ``UNTIL_DONE`` Work run.

    ``{work_request, goal: {pass, max_passes}}`` when ``client_message_id`` is the latest send of the run
    bound to the root, else ``{}`` (an operator's own turn on that root, or a root no run owns). The pass
    is 1-based: the run's first turn is pass 1, each continuation the next.
    """

    bound = binding(root_session_id) if root_session_id and client_message_id else None
    if bound is None or bound.cmid != str(client_message_id):
        return {}
    return {"work_request": bound.request_id, "goal": {"pass": bound.turns + 1, "max_passes": MAX_PASSES}}


def unbind(root_session_id: str) -> None:
    chat_goal_binding_path(root_session_id).unlink(missing_ok=True)


# ── a chat goal no Work run owns, parked by the judge ─────────────────────


@dataclass(frozen=True)
class ChatGoalPark:
    root_session_id: str
    #: The settled turn's arguments minus the ones that name that one send; the continuation's template.
    turn_args: Mapping[str, Any] = field(default_factory=dict)
    #: The settled turn's client message id; the continuation's id is derived from it.
    after_cmid: str = ""


def park(record: ChatGoalPark) -> ChatGoalPark:
    write_json_atomic(chat_goal_park_path(record.root_session_id),
                      {**asdict(record), "turn_args": dict(record.turn_args)})
    return record


def _read_park(path: Any) -> ChatGoalPark | None:
    try:
        return ChatGoalPark(**json.loads(path.read_text(encoding="utf-8")))
    except (OSError, ValueError, TypeError):
        return None


def parked() -> list[ChatGoalPark]:
    """Every root whose chat goal waits on a judge barrier with no Work run bound."""

    return _records(chat_goal_parks_dir(), _read_park)


def unpark(root_session_id: str) -> None:
    chat_goal_park_path(root_session_id).unlink(missing_ok=True)
