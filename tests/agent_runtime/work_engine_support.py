"""A Work executor for tests that claim through ``runtime.work.*``: each started turn is a real lent run waiting on a
recorded session owner (as ``PersonaTurnExecutor.submit_from`` sends it), so ``live_runs`` reads it, and no turn runs."""

from __future__ import annotations

from contextlib import closing

from agent_runtime.work import Reason
from tests.agent_runtime.chat_seed import chat_store, stored_chat
from tests.agent_runtime.recorded_owner import RecordedOwner


def queue_on(monkeypatch, root_of) -> list[bool]:
    """Point ``PersonaTurnExecutor`` at a chat root (``root_of(instances, *, persona_id, persona_instance_id)``) and
    stop its queued turns waking the real send runner; the returned list gains an item per wake."""

    from agent_runtime import agents
    from agent_runtime.chat_turn.engine import send_runner_wake

    woken: list[bool] = []
    monkeypatch.setattr(agents, "resolve_default_chat_session_id_for_instance", root_of)
    monkeypatch.setattr(send_runner_wake, "wake_queued_send_runner", lambda: woken.append(True))
    return woken


class LendingExecutor:
    def __init__(self) -> None:
        self.owner = RecordedOwner()
        self.started = []
        self.origins = []
        self.workdirs = []
        self.refuse: Reason | None = None

    def can_start(self, a):
        return self.refuse

    def start_from(self, a, origin, workdir=None):
        from agent_runtime.chat_turn import LentRun, submit_lent_run
        from agent_runtime.chats import chat_session_db_path
        from gateway.owner_identity import host_owner_subject

        self.started.append(a)
        self.origins.append(dict(origin))
        self.workdirs.append(workdir)
        root, author = f"root-{a.persona_instance_id}", f"work:{a.request_id}"
        with closing(chat_store()) as db:
            if db.sessions.get(root) is None:
                stored_chat(db, root, "neko", persona_instance_id=a.persona_instance_id)
        origin = {**origin, "kind": "work", "work": a.request_id, "rows": [ref.items() for ref in a.rows]}
        submit_lent_run(self.owner, chat_session_db_path().parent, root, a.brief.title, subject=host_owner_subject(),
                        submission_id=author, turn_author={"id": author, "name": "Row", "is_bot": True}, origin=origin)
        return LentRun(root, author, origin)

    def settle(self, a) -> None:
        """The agent's oldest run ran and is over."""
        self.owner.take(f"root-{a.persona_instance_id}")
        self.owner.end(f"root-{a.persona_instance_id}")
