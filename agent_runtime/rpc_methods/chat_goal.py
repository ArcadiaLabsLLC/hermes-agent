"""``runtime.chat.goal.set | status | pause | resume | clear`` — upstream's goal engine on a chat root.

Dispatcher plan ``docs/agent-runtime-harness/archive/dispatcher-and-libraries-2026-10-18.md`` §5 (B3,
``RT-GOAL-ENGINE-DOOR``). Each verb is one row of ``agent_runtime.chat_turn.engine.chat_goal.OPS`` over
``GoalManager(params["session_id"])`` and answers ``{"goal": <state>}``. ``console`` tier: a goal
drives an agent with tools turn after turn. The SessionDB read runs off the reader lane
(``spawn_reply``), as every Work verb does. Refusals: ``invalid_request`` (-32602), ``no_goal`` (4001),
and the one owner rule's (``persona_chat_history.messages.existing_chat_session``): a scoped caller (a paired
device's checked ``client_scope``) acts on its account's chat or an untagged one and is refused another
account's ``conversation_owner_changed`` (4090) with nothing written. A chat no saved row places is refused to
every caller (``session_not_found``): its goal would land in a store that chat is not in.
"""

from __future__ import annotations

from typing import Any

from agent_runtime.vocabulary import TIER_CONSOLE
from agent_runtime.chat_turn import GoalOp
from agent_runtime.serve import defer_or_refuse, err, ok
from agent_runtime.serve import method
from agent_runtime.work import Reason, WorkRefused

__layer__ = "lanes"
__all__ = ["GOAL_METHOD_PREFIX"]

GOAL_METHOD_PREFIX = "runtime.chat.goal."


def _goal_reply(rid: Any, op: str, params: dict) -> dict:
    from agent_runtime.chat_turn import execute
    from agent_runtime.chats import chat_refusal_code, existing_persona_chat_messages, request_client_scope

    session_id = str(params.get("session_id") or "").strip()
    # MUTATION: skip this check and test_chat_owner_reach's other-account goal verbs answer, red.
    if session_id:
        placed = existing_persona_chat_messages(session_id=session_id, check_only=True,
                                                client_scope=request_client_scope(params))
        if not placed["ok"]:
            reason = str(placed["error_kind"])
            return err(rid, chat_refusal_code(reason), "This chat could not be used.", {"reason": reason})
    return ok(rid, execute(op, params, refused=lambda kind, detail: WorkRefused(Reason(kind), detail)))


def _goal_method(op: str):
    def handle(rid, params, context):
        return defer_or_refuse(rid, GOAL_METHOD_PREFIX + op, context,
                               lambda: _goal_reply(rid, op, dict(params or {})))
    return handle


def _register() -> None:
    for op in GoalOp:
        method(GOAL_METHOD_PREFIX + op.value, tier=TIER_CONSOLE)(_goal_method(op.value))


_register()
