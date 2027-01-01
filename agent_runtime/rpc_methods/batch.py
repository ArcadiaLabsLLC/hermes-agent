"""``runtime.batch.status | land | approve`` — a batch is a task, landed and approved here (owner ruling 2026-12-21).

Each method checks nothing of its own: it calls the work door's ``batch_request`` (authorize, scope, run;
``work/boards/batch/requests.py``) and shapes a refusal. Console tier, deferred through ``spawn_reply`` (every
call reads or writes git). Scope is the Work scope: ``install_id`` plus the opaque ``owner``
(``work.model.WorkScope``). A refusal answers its own wire code with ``{"reason", "detail"}``, a ``work_store.reasons.Reason`` word. Every reply carries ``version`` and ``install_id``. Params beyond scope: ``status`` ``batch_id?``; ``land``
and ``approve`` ``batch_id`` (the task's row id).
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any

from agent_runtime.rpc_methods.account_fence import workspace_reader
from agent_runtime.vocabulary import TIER_CONSOLE
from agent_runtime.serve_methods import defer_or_refuse, err, ok
from agent_runtime.work import BATCH_OPERATIONS, Reason, WorkRefused

__layer__ = "lanes"
__all__ = ["register"]

def _batch_reply(rid: Any, operation: str, params: Mapping[str, Any], context: Any) -> dict[str, Any]:
    from agent_runtime.work import batch_request

    try:
        return ok(rid, batch_request(operation, params, context.authority, reads=workspace_reader(context)))
    except WorkRefused:
        raise
    except (KeyError, TypeError, ValueError):
        return err(rid, -32602, "Invalid batch request.", {"reason": Reason.INVALID.value})


def _batch_method(operation: str) -> Callable[[Any, dict, Any], dict]:
    def handle(rid: Any, params: dict, context: Any) -> dict:
        return defer_or_refuse(rid, "runtime.batch." + operation, context,
                               lambda: _batch_reply(rid, operation, dict(params or {}), context))
    return handle


def register(method: Callable[..., Any]) -> None:
    for operation in BATCH_OPERATIONS:
        method("runtime.batch." + operation, tier=TIER_CONSOLE)(_batch_method(operation))
