"""``runtime.schedule.arm | disarm | list | pause | resume`` — the desktop runtime's scheduler (``ServeTickScheduler``).

Dispatcher plan ``docs/agent-runtime-harness/archive/dispatcher-and-libraries-2026-10-18.md`` §2.3, §4
(B4, ``RT-DISPATCH-B4-SCHEDULER``). Each verb is one row of ``work_store.schedule_ops.OPS`` and runs off
the reader lane (``spawn_reply``), as every Work verb does. ``console`` tier: an armed schedule starts
agent turns on a clock. The Launcher arms a hermes schedule only through ``arm`` (plan §4). Refusals:
``invalid_request`` / ``schedule_invalid`` (-32602), ``schedule_not_found`` (4001, ``pause`` / ``resume`` of a
key nothing is armed under), the rest (``automation_off``, ``machine_identity_unavailable``)
4090, each with ``data.reason``.
"""

from __future__ import annotations

from typing import Any

from agent_runtime.vocabulary import TIER_CONSOLE
from agent_runtime.serve import defer_or_refuse, ok
from agent_runtime.serve import method
from agent_runtime.work import OPS

__layer__ = "lanes"
__all__ = ["SCHEDULE_METHOD_PREFIX", "SCHEDULE_OPS"]

SCHEDULE_METHOD_PREFIX = "runtime.schedule."
SCHEDULE_OPS = tuple(OPS)


def _schedule_reply(rid: Any, op: str, params: dict) -> dict:
    from agent_runtime.work import ServeTickScheduler, execute, scheduler_hooks

    # The arm checks the workspace's batch automation and pins a task's note: hooks the boards hand in.
    return ok(rid, execute(op, params, armed_by="operator", scheduler=ServeTickScheduler(**scheduler_hooks())))


def _schedule_method(op: str):
    def handle(rid, params, context):
        return defer_or_refuse(rid, SCHEDULE_METHOD_PREFIX + op, context,
                               lambda: _schedule_reply(rid, op, dict(params or {})))
    return handle


def _register() -> None:
    for op in SCHEDULE_OPS:
        method(SCHEDULE_METHOD_PREFIX + op, tier=TIER_CONSOLE)(_schedule_method(op))


_register()
