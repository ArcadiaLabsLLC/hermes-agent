"""``runtime.schedule.arm | disarm | list | pause | resume | move`` — the desktop runtime's scheduler (``ServeTickScheduler``).

Dispatcher plan ``docs/agent-runtime-harness/archive/dispatcher-and-libraries-2026-10-18.md`` §2.3, §4
(B4, ``RT-DISPATCH-B4-SCHEDULER``). Each verb is one row of ``work_schedules.SCHEDULE_VERBS`` and runs off
the reader lane (``spawn_reply``), as every Work verb does. ``console`` tier: an armed schedule starts
agent turns on a clock. The Launcher arms a hermes schedule only through ``arm`` (plan §4). Refusals:
``invalid_request`` / ``schedule_invalid`` (-32602), ``schedule_not_found`` (4001, ``pause`` / ``resume`` / ``move`` of a
key nothing is armed under), the rest (``machine_identity_unavailable``, …)
4090, each with ``data.reason``. A schedule is this computer's account's own: a paired caller not proven to be on it is
refused every verb (``other_account``, ``signed_out_here``). ``client_scope`` names the account that asks (a device's is the
one its pairing bound): it is told of its own jobs, and changes those alone.
"""

from __future__ import annotations

from typing import Any

from agent_runtime.vocabulary import TIER_CONSOLE
from agent_runtime.serve_methods import ERR_CONFLICT, defer_or_refuse, err, ok
from agent_runtime.serve_methods import method
from agent_runtime.serve_methods.serve_rpc.caller_scope import caller_client_scope
from agent_runtime.rpc_methods.account_fence import on_this_account
from agent_runtime.work_schedules import SCHEDULE_VERBS

__layer__ = "lanes"
__all__ = ["SCHEDULE_METHOD_PREFIX"]

SCHEDULE_METHOD_PREFIX = "runtime.schedule."


def _schedule_reply(rid: Any, op: str, params: dict, context: Any) -> dict:
    from agent_runtime.chat_history import chat_owner_refusal
    from agent_runtime.chats import ConversationOwnerError
    from agent_runtime.devices import device_note, peer_store_root
    from agent_runtime.work import accounts_own_refusal, scheduler_hooks
    from agent_runtime.work_schedules import ServeTickScheduler, execute

    # Arming too: its answer is the schedule already under the key.
    # MUTATION: skip this and test_what_is_the_accounts_own's other account reads every prompt.
    if not on_this_account(context):
        raise accounts_own_refusal()
    # MUTATION: leave the account out and test_a_job_is_its_persons' other person is told of the job.
    try:
        account = caller_client_scope(params, context.caller if context is not None else None)
    except ConversationOwnerError as unproven:
        return err(rid, ERR_CONFLICT, unproven.reason, {"reason": unproven.reason})
    trigger = params.get("trigger") if op == "arm" else None
    root = trigger.get("root") if isinstance(trigger, dict) else None
    # A schedule that waits for a chat to go idle says when it does, and one that runs in a chat writes there.
    for chat in filter(None, (root, params.get("chat_id"))):
        if (refusal := chat_owner_refusal(str(chat), params.get("client_scope"))) is not None:
            return err(rid, ERR_CONFLICT, refusal["error"], {"reason": refusal["error_kind"]})
    # The arm pins a task's note: a hook the boards hand in.
    caller = context.caller if context is not None else None
    device = device_note(peer_store_root(), caller.device_id) if caller is not None and caller.device_id else None
    return ok(rid, execute(op, params, armed_by="operator", scheduler=ServeTickScheduler(**scheduler_hooks()),
                           device=device, account=account))


def _schedule_method(op: str):
    def handle(rid, params, context):
        return defer_or_refuse(rid, SCHEDULE_METHOD_PREFIX + op, context,
                               lambda: _schedule_reply(rid, op, dict(params or {}), context))
    return handle


def _register() -> None:
    for op in SCHEDULE_VERBS:
        method(SCHEDULE_METHOD_PREFIX + op, tier=TIER_CONSOLE)(_schedule_method(op))


_register()
