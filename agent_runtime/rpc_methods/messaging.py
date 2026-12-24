"""``runtime.messaging.*``: the agents' bots on chat apps, as named calls.

Wiring over the ``messaging`` door (:mod:`agent_runtime.messaging`). Who may write to this computer's agents from an app
is this computer's own account's to read and change, on this computer or a device proven to be on it, as its schedules
are; and a bot one account set up is no other's. A token is set and cleared on this computer alone
(``LOCAL_CONSOLE_METHODS``). Registered only where the bots run: no phone has them.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from agent_runtime.chats import client_scope
from agent_runtime.messaging import MESSAGING_VERBS, run_messaging_verb
from agent_runtime.rpc_methods.account_fence import on_this_account
from agent_runtime.serve_methods import RpcContext, is_machine_owner, ok

__layer__ = "lanes"
__all__ = ["METHOD_PREFIX", "TIERS", "register"]

METHOD_PREFIX = "runtime.messaging."
TIERS: dict[str, str] = {METHOD_PREFIX + op: tier for op, (tier, _run) in MESSAGING_VERBS.items()}


def _verb(op: str):
    def handle(rid: Any, params: Any, context: RpcContext | None = None) -> dict:
        # MUTATION: skip this and test_who_may_write_from_a_platform's other account's phone lets a person in.
        if not on_this_account(context):
            from agent_runtime.work import accounts_own_refusal

            raise accounts_own_refusal()
        params = params if isinstance(params, Mapping) else {}
        # This computer's own console names the account it is signed in as; a device's is the one it proved.
        principal = getattr(context, "principal", None)
        account = client_scope(params.get("client_scope")) if principal is None else principal.client_scope
        answer = run_messaging_verb(op, params, account=account)
        # MUTATION: leave it and test_who_may_write_from_a_platform's phone reads where a file of this computer lies.
        if answer.get("earlier_setup") and not (context is None or is_machine_owner(context.caller)):
            answer["earlier_setup"] = None
        return ok(rid, answer)
    return handle


def register(method) -> None:
    for op, (tier, _run) in MESSAGING_VERBS.items():
        method(METHOD_PREFIX + op, tier=tier)(_verb(op))
