"""``runtime.chat.goal.set | status | pause | resume | clear`` — upstream's goal engine on a chat root.

Dispatcher plan ``docs/agent-runtime-harness/archive/dispatcher-and-libraries-2026-10-18.md`` §5 (B3,
``RT-GOAL-ENGINE-DOOR``). Each verb is one row of ``agent_runtime.chat_turn.engine.chat_goal.OPS`` over
``GoalManager(params["session_id"])`` and answers ``{"goal": <state>}``. ``console`` tier: a goal
drives an agent with tools turn after turn. The SessionDB read runs off the reader lane
(``spawn_reply``), as every Work verb does. Refusals: ``invalid_request`` (-32602), ``no_goal`` (4001),
and the one owner rule's (``persona_chat_history.messages.chat_owner_refusal``): a scoped caller (a paired
device's checked ``client_scope``) acts on its account's chat or an untagged one and is refused another
account's ``conversation_owner_changed`` (4090) with nothing written.
"""

from __future__ import annotations

from typing import Any

from agent_runtime.vocabulary import TIER_CONSOLE
from agent_runtime.chat_turn import GoalOp
from agent_runtime.serve.rpc.serve_rpc.protocol import ERR_CONFLICT, ERR_HANDLER_FAILED, ERR_INVALID_PARAMS, ERR_NOT_FOUND, \
    defer_or_refuse, err, ok
from agent_runtime.serve.rpc.serve_rpc.registry import method
from agent_runtime.work import Reason, WorkRefused

__layer__ = "lanes"
__all__ = ["GOAL_METHOD_PREFIX", "REFUSAL_CODES"]

GOAL_METHOD_PREFIX = "runtime.chat.goal."
REFUSAL_CODES: dict[Reason, int] = {Reason.INVALID: ERR_INVALID_PARAMS, Reason.NO_GOAL: ERR_NOT_FOUND}


def _goal_reply(rid: Any, op: str, params: dict) -> dict:
    from agent_runtime.chat_turn import execute
    from agent_runtime.serve.rpc.serve_rpc.chat_prompt_context import chat_owner_refusal_frame

    session_id = str(params.get("session_id") or "").strip()
    # MUTATION: skip this check and test_chat_owner_reach's other-account goal verbs answer, red.
    if session_id and (refused := chat_owner_refusal_frame(rid, params, session_id)) is not None:
        return refused
    try:
        reply = execute(op, params, refused=lambda kind, detail: WorkRefused(Reason(kind), detail))
        if op in (GoalOp.PAUSE, GoalOp.CLEAR):
            from agent_runtime.work import stop_with_goal

            # MUTATION: drop this call and test_chat_goal_rpc's pause-stops-the-run row reddens.
            stop_with_goal(str(params.get("session_id")))
        return ok(rid, reply)
    except WorkRefused as refusal:
        return err(rid, REFUSAL_CODES.get(refusal.reason, ERR_CONFLICT), "This goal request could not be accepted.",
                   {"reason": refusal.reason.value, "detail": refusal.detail})
    except Exception:
        return err(rid, ERR_HANDLER_FAILED, "The goal could not be read or written.", {"reason": "goal_unavailable"})


def _goal_method(op: str):
    def handle(rid, params, context):
        return defer_or_refuse(rid, GOAL_METHOD_PREFIX + op, context,
                               lambda: _goal_reply(rid, op, dict(params or {})))
    return handle


def _register() -> None:
    for op in GoalOp:
        method(GOAL_METHOD_PREFIX + op.value, tier=TIER_CONSOLE)(_goal_method(op.value))


_register()
