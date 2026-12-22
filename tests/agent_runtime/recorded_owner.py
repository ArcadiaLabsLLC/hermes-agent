"""The session owner as Hermes meets it, with no gateway and no model: it runs what a test says it runs.

``recorded_owner`` answers the owner's control socket (``store.owner_work`` reads it through its own code) and stands
where Hermes makes its ``AuthorityClient``. Every message it takes, and every turn a test starts, is a real admission in
the chat's own store, so what reads those reads the truth. The chat must be in the store at ``home`` first
(``chat_seed.stored_chat``). What the owner itself does with a turn is proved on a real one: ``persona_turns``.
"""

from __future__ import annotations

import time
from contextlib import closing
from pathlib import Path
from typing import Any

import pytest

from persistence.conversation.messages import NewMessage
from tests._downstream.state_db_scope import open_test_store


class RecordedOwner:
    def __init__(self) -> None:
        self.answers = True  # False: it holds its lock and says nothing
        self.sent: list[dict[str, Any]] = []  # each submit, as its sender made it
        self.goals: dict[str, str] = {}
        self.refuses: Exception | None = None  # what the next submits are answered
        self._running: dict[str, dict[str, Any]] = {}
        self._epochs: dict[Path, int] = {}

    # ── what a test says ──

    def start(self, session_id: str, home: Path | None = None, *, text: str = "hi", submission_id: str = "turn-1",
              subject: str | None = None, waiting: bool = False, **says: Any) -> str:
        """A turn of the chat runs now; its admission id. ``says``: more of the owner's word (``current_tool``, …)."""
        home = self._home(home)
        admission = self._admit(home, session_id, text, submission_id, subject)
        with closing(open_test_store(db_path=home / "state.db")) as db:
            turn = db.admissions.claim(epoch=self._epochs[home], session_id=session_id)
            db.messages.append(session_id, NewMessage(role="user", content=text))
        self._running[session_id] = {"home": home, "turn": turn, "unit": {
            "kind": "chat", "session": f"agent:{self._profile(home)}:local:dm:{session_id}", "waiting_for_user": waiting,
            **says}}
        return admission

    def end(self, session_id: str, outcome: str = "completed", *, reply: str = "done") -> None:
        ran = self._running.pop(session_id)
        with closing(open_test_store(db_path=ran["home"] / "state.db")) as db:
            db.messages.append(session_id, NewMessage(role="assistant", content=reply))
            db.admissions.settle(epoch=self._epochs[ran["home"]], admission_id=ran["turn"].admission_id,
                                 generation=ran["turn"].generation, outcome=outcome, result={"final_response": reply})

    def start_request(self, dispatch_id: str, *, sender_root: str, session_id: str, home: Path | None = None,
                      **request: Any) -> str:
        """A turn of the chat ``session_id`` runs for the request ``dispatch_id`` an agent sent from ``sender_root``;
        its admission id."""
        from agent_runtime import agent_requests
        from agent_runtime.agent_requests.on_owner import agent_subject
        from agent_runtime.agents import install_id
        from agent_runtime.chat_turn import note_run
        from agent_runtime.running_work import REQUEST_ORIGIN_KEY, install_owner_route

        install_owner_route(agent_requests)
        home = self._home(home)
        asker = agent_subject(install_id(), request.setdefault("sender_agent", "asker"))
        note_run(f"dispatch:{dispatch_id}", session_id, {REQUEST_ORIGIN_KEY: {
            "dispatch_id": dispatch_id, "sender_root": sender_root, "dispatched_at": time.time(), "subject": asker,
            **request}}, home=str(home))
        return self.start(session_id, home, submission_id=f"dispatch:{dispatch_id}", subject=asker)

    # ── what Hermes asks: ``AuthorityClient``'s calls a sender makes ──

    def submit(self, profile_home, session_id, text, *, subject, submission_id, turn_author):
        if self.refuses is not None:
            raise self.refuses
        self.sent.append({"home": Path(profile_home), "session_id": session_id, "text": text, "subject": subject,
                          "submission_id": submission_id, "turn_author": turn_author})
        admission = self._admit(Path(profile_home), session_id, text, submission_id, subject)
        return self.receipt(profile_home, session_id, admission)

    def receipt(self, profile_home, session_id, admission_id, *, include_result=False):
        with closing(open_test_store(db_path=Path(profile_home) / "state.db")) as db:
            row = db.admissions.get(admission_id=admission_id)
        return {"admission_id": admission_id, "status": str(row.status), "outcome": row.outcome,
                "execution_generation": row.generation}

    def set_goal(self, profile_home, session_id, objective, **_how):
        return self.goals.setdefault(session_id, objective) == objective

    def clear_goal(self, profile_home, session_id):
        self.goals.pop(session_id, None)

    def running_turns(self, profile_home, turn_ids):
        return {}

    # ── how it is reached ──

    def _control(self, ask):
        def answered(root, verb, **how):
            if verb != "active-work":
                return ask(root, verb, **how)
            units = [ran["unit"] for ran in self._running.values()]
            return ({"active_work": units} if self.answers else None), True

        return answered

    def _admit(self, home, session_id, text, submission_id, subject):
        from gateway.owner_identity import host_owner_subject

        with closing(open_test_store(db_path=home / "state.db")) as db:
            if home not in self._epochs:
                self._epochs[home] = db.runtime.begin_epoch(instance_id="recorded")
            row, _new = db.admissions.admit(epoch=self._epochs[home], principal_id=subject or host_owner_subject(),
                                            session_id=session_id, request_id=submission_id, payload={"text": text})
        return row.admission_id

    @staticmethod
    def _home(home):
        from agent_runtime.chats import chat_session_db_path

        return Path(home) if home is not None else Path(chat_session_db_path()).parent

    @staticmethod
    def _profile(home):
        return home.name if home.parent.name == "profiles" else "main"


@pytest.fixture
def recorded_owner(monkeypatch):
    """A :class:`RecordedOwner` that runs nothing yet, for the root this process has now."""
    from agent_runtime import chat_turn
    from gateway import control_socket
    from hermes_constants import get_default_hermes_root, get_hermes_home

    owner = RecordedOwner()
    root = get_default_hermes_root(home=get_hermes_home())
    root.mkdir(parents=True, exist_ok=True)
    (root / "gateway.lock").touch()  # what says an owner was ever started here
    monkeypatch.setattr(control_socket, "query_gateway_control_checked",
                        owner._control(control_socket.query_gateway_control_checked))
    monkeypatch.setattr(chat_turn, "AuthorityClient", lambda *_a: owner)
    return owner
