"""A Work engine for tests that claim through ``runtime.work.*``: the real ``WorkEngine`` over the real board sync,
with an executor that queues each started turn on the real send queue (as ``PersonaTurnExecutor.start_from``
does), so ``live_runs`` reads it, and runs no turn."""

from __future__ import annotations

from agent_runtime.chat_turn import chat_root_send_queue as send_queue
from agent_runtime.work import ExecutorKind, Reason, Run, RunStatus, WorkEngine


class QueueingExecutor:
    kind = ExecutorKind.PERSONA_TURN

    def __init__(self) -> None:
        self.started = []
        self.refuse: Reason | None = None

    def can_start(self, a):
        return self.refuse

    def start_from(self, a, origin):
        self.started.append(a)
        root, cmid = f"root-{a.persona_instance_id}", f"work-{a.request_id}"
        send_queue.enqueue(root, cmid, {send_queue.ORIGIN_ARG: {**origin, "kind": "work", "work": a.request_id,
                                                                  "rows": [ref.items() for ref in a.rows]}})
        return Run(f"{root}/{cmid}", a.request_id, a, root, cmid, "now", RunStatus.QUEUED)


def test_engine() -> WorkEngine:
    from agent_runtime.work import engine_hooks

    return WorkEngine(executor=QueueingExecutor(), **engine_hooks())
