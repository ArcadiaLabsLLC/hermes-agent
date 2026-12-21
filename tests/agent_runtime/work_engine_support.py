"""A Work executor for tests that claim through ``runtime.work.*``: an executor that queues each started turn on the real send queue (as ``PersonaTurnExecutor.start_from``
does), so ``live_runs`` reads it, and runs no turn."""

from __future__ import annotations

from agent_runtime.chat_turn import chat_root_send_queue as send_queue
from agent_runtime.chat_turn.engine.queue_turn import Queued
from agent_runtime.work import Reason


def queue_on(monkeypatch, root_of) -> list[bool]:
    """Point ``PersonaTurnExecutor`` at a chat root (``root_of(instances, *, persona_id, persona_instance_id)``) and
    stop its queued turns waking the real send runner; the returned list gains an item per wake."""

    from agent_runtime import agents
    from agent_runtime.chat_turn.engine import send_runner_wake

    woken: list[bool] = []
    monkeypatch.setattr(agents, "resolve_default_chat_session_id_for_instance", root_of)
    monkeypatch.setattr(send_runner_wake, "wake_queued_send_runner", lambda: woken.append(True))
    return woken


class QueueingExecutor:
    def __init__(self) -> None:
        self.started = []
        self.workdirs = []
        self.refuse: Reason | None = None

    def can_start(self, a):
        return self.refuse

    def start_from(self, a, origin, workdir=None):
        self.started.append(a)
        self.workdirs.append(workdir)
        root, cmid = f"root-{a.persona_instance_id}", f"work-{a.request_id}"
        send_queue.enqueue(root, cmid, {send_queue.ORIGIN_ARG: {**origin, "kind": "work", "work": a.request_id,
                                                                  "rows": [ref.items() for ref in a.rows]}})
        return Queued(f"{root}/{cmid}", "now", 1, False)
