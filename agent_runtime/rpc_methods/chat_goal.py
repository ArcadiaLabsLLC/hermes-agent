"""``runtime.chat.goal.set | status | pause | resume | clear`` — upstream's goal engine on a chat root.

Dispatcher plan ``docs/agent-runtime-harness/archive/dispatcher-and-libraries-2026-10-18.md`` §5 (B3,
``RT-GOAL-ENGINE-DOOR``). Each verb is one row of ``agent_runtime.chat_settings.chat_goal.OPS`` over
``GoalManager(params["session_id"])`` and answers ``{"goal": <state>}``. ``console`` tier: a goal
drives an agent with tools turn after turn. The SessionDB read runs off the reader lane
(``spawn_reply``), as every Work verb does. Refusals: ``invalid_request`` (-32602), ``no_goal`` (4001),
and the one owner rule's (``chat_history.messages.existing_chat_session``): a scoped caller (a paired
device's checked ``client_scope``) acts on its account's chat or an untagged one and is refused another
account's ``conversation_owner_changed`` (4090) with nothing written. A chat no saved row places is refused to
every caller (``session_not_found``): its goal would land in a store that chat is not in.
"""

from __future__ import annotations

from typing import Any

from agent_runtime.vocabulary import TIER_CONSOLE
from agent_runtime.chat_settings import GoalOp
from agent_runtime.serve_methods import defer_or_refuse, err, ok
from agent_runtime.serve_methods import method
from agent_runtime.work import Reason, WorkRefused

__layer__ = "lanes"
__all__ = ["GOAL_METHOD_PREFIX", "note_who_asked"]

GOAL_METHOD_PREFIX = "runtime.chat.goal."


def note_who_asked(context: Any, session_id: str) -> None:
    """A paired device's goal is noted as its own (``devices.device_goals``), so it stops with the device."""
    from agent_runtime.chat_settings import chat_goal
    from agent_runtime.devices import note_a_devices_goal
    from agent_runtime.vocabulary import CALLER_DEVICE

    caller = context.caller if context is not None else None
    if getattr(caller, "kind", None) == CALLER_DEVICE and (state := chat_goal.manager(session_id).state) is not None:
        note_a_devices_goal(caller.device_id, state)


def _goal_reply(rid: Any, op: str, params: dict, context: Any = None) -> dict:
    from agent_runtime.chat_settings import execute
    from agent_runtime.chats import request_client_scope
    from agent_runtime.rpc_methods.chat_refusal_codes import chat_refusal_code
    from agent_runtime.chat_history import existing_chat

    session_id = str(params.get("session_id") or "").strip()
    # MUTATION: skip this check and test_chat_owner_reach's other-account goal verbs answer, red.
    if session_id:
        placed = existing_chat(session_id, client_scope=request_client_scope(params))
        if not placed["ok"]:
            reason = str(placed["error_kind"])
            return err(rid, chat_refusal_code(reason), "This chat could not be used.", {"reason": reason})
    answer = execute(op, params, refused=lambda kind, detail: WorkRefused(Reason(kind), detail))
    if op in (GoalOp.SET, GoalOp.RESUME):
        note_who_asked(context, session_id)
    return ok(rid, answer)


def _goal_method(op: str):
    def handle(rid, params, context):
        return defer_or_refuse(rid, GOAL_METHOD_PREFIX + op, context,
                               lambda: _goal_reply(rid, op, dict(params or {}), context))
    return handle


def _register() -> None:
    for op in GoalOp:
        method(GOAL_METHOD_PREFIX + op.value, tier=TIER_CONSOLE)(_goal_method(op.value))


_register()
